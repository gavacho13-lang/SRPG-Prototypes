#!/usr/bin/env python3
"""SRPG Beat-Em-Up prototype (rules v0.6 draft; see RULES_CHANGES.txt for the change log).

Run:  python main.py            (needs: pip install pygame)
      python main.py --selftest (checks the fight rules, no window)
      python main.py --seed 42  (repeatable dice)
"""
import random
import sys
from collections import deque

import pygame

W, H = 1280, 720
COLS, ROWS = 12, 6
TW, TH, SK = 84, 64, 24          # tile width/height, row skew
OX, OY = 60, 140                 # map origin
EXCHANGES = 3
SUPER_MAX = 3
HERO_MOVE = 3
GRUNT_MIN_COL = 5            # grunts start in the right half (column 6 of 12 or later)
BOSS_START = (11, 3)
STEP_TIME = 0.11             # seconds per tile in movement animations
POTION_HEAL = 40
START_POTIONS = 2
DMG = {"quick": 10, "heavy": 20, "throw": 15, "command": 28, "super": 60}

# Enemy D20 tendency tables: (low, high, result)
# No fumbles in the game (archived in RULES_CHANGES.txt). Only the Boss can crit.
# Attack Grunt: 60% attack, 20% block, 20% throw
ATTACKER_TABLE = [(1, 12, "attack"), (13, 16, "block"), (17, 20, "throw")]
# Block Grunt: 20% attack, 60% block, 20% throw
BLOCKER_TABLE = [(1, 4, "attack"), (5, 16, "block"), (17, 20, "throw")]
# Boss: 45% attack, 20% block, 25% throw, 10% crit
BOSS_TABLE = [(1, 9, "attack"), (10, 13, "block"), (14, 18, "throw"), (19, 20, "crit")]


def table_lookup(table, roll):
    for lo, hi, res in table:
        if lo <= roll <= hi:
            return res


def table_pct(table):
    out = {}
    for lo, hi, res in table:
        out[res] = out.get(res, 0) + (hi - lo + 1) * 5
    return out


# ---------------------------------------------------------------- rules
class Act:
    def __init__(self, kind, height=None, speed=None, command=False):
        self.kind, self.height, self.speed, self.command = kind, height, speed, command

    def label(self):
        if self.kind == "attack":
            if self.height == "high":
                return f"{self.speed.title()} Overhead"
            return "Crouching Attack" if self.speed == "quick" else "Low Heavy Attack"
        if self.kind == "throw":
            return "Command Throw" if self.command else "Throw"
        if self.kind == "block":
            return f"Block {self.height.title()}"
        return "SUPER ATTACK"

    def damage(self):
        if self.kind == "attack":
            return DMG[self.speed]
        if self.kind == "throw":
            return DMG["command" if self.command else "throw"]
        return DMG["super"] if self.kind == "super" else 0


def roll_enemy(unit, rng):
    """Enemy D20 roll plus sub-action D6 rolls. Returns (roll, result, Act or None)."""
    roll = rng.randint(1, 20)
    res = table_lookup(unit.table, roll)
    act = None
    if res in ("attack", "crit"):
        height = "high" if rng.randint(1, unit.atk_high[0]) <= unit.atk_high[1] else "low"
        speed = "quick" if rng.randint(1, 6) <= (2 if unit.boss else 3) else "heavy"
        act = Act("attack", height, "heavy" if res == "crit" else speed)  # a crit is a Heavy attack
    elif res == "block":
        act = Act("block", "high" if rng.randint(1, unit.blk_high[0]) <= unit.blk_high[1] else "low")
    elif res == "throw":
        act = Act("throw")  # enemies have no Command Throw in the prototype
    return roll, res, act


def x15(n):
    return int(n * 1.5 + 0.5)


def resolve(h, luck, e, eres):
    """Section 5.7. h: hero Act, luck: hero D20 (None for Super), e: enemy Act (None on a Super exchange),
    eres: enemy table result (None on a Super exchange). Returns dict hd, ed, sup, text."""
    o = {"hd": 0, "ed": 0, "sup": 0, "text": []}
    t = o["text"]
    if h.kind == "super":
        o["ed"] = DMG["super"]
        t.append("The Super Attack lands! It cannot be stopped.")
        return o
    hc, ec = luck == 20, eres == "crit"
    if hc and h.kind == "block":            # 1. perfect block beats everything, even an enemy crit
        o["sup"] = 2
        t.append("PERFECT BLOCK! Enemy action stopped. +2 Super.")
        return o
    if hc or ec:                            # 2. critical hits ignore the matchup
        if hc:
            o["ed"] = x15(h.damage())
            t.append("CRITICAL HIT from your hero!")
        if ec:
            o["hd"] = x15(DMG["heavy"])
            t.append("CRITICAL HIT from the enemy!")
        return o
    hk, ek = h.kind, e.kind
    if hk == "attack" and ek == "attack":
        if h.speed == e.speed:
            o["hd"], o["ed"] = e.damage(), h.damage()
            t.append("Same speed: both fighters are hit.")
        elif h.speed == "quick":
            o["ed"] = h.damage()
            t.append("Your Quick attack interrupts the Heavy attack.")
        else:
            o["hd"] = e.damage()
            t.append("Their Quick attack interrupts your Heavy attack.")
    elif hk == "attack" and ek == "throw":
        if e.command and h.speed == "heavy":
            o["hd"] = e.damage()
            t.append("Their Command Throw beats your Heavy attack.")
        else:
            o["ed"] = h.damage()
            t.append("Your attack beats their throw.")
    elif hk == "throw" and ek == "attack":
        if h.command and e.speed == "heavy":
            o["ed"] = h.damage()
            t.append("Your Command Throw beats their Heavy attack.")
        else:
            o["hd"] = e.damage()
            t.append("Their attack beats your throw.")
    elif hk == "throw" and ek == "block":
        o["ed"] = h.damage()
        t.append("Throw beats Block.")
    elif hk == "block" and ek == "throw":
        o["hd"] = e.damage()
        t.append("Their throw beats your Block.")
    elif hk == "throw" and ek == "throw":
        t.append("Throw break. Nobody takes damage.")
    elif hk == "block" and ek == "block":
        t.append("Both fighters block. Nothing happens.")
    elif hk == "attack" and ek == "block":
        if h.height == e.height:
            t.append("Your attack is blocked.")
        else:
            o["ed"] = h.damage()
            t.append(f"Your {h.label()} hits through their {e.height.title()} block.")
    elif hk == "block" and ek == "attack":
        if h.height == e.height:
            o["sup"] = 1
            t.append("Blocked! +1 Super.")
        else:
            o["hd"] = e.damage()
            t.append(f"Their {e.label()} hits through your {h.height.title()} block.")
    return o


# ---------------------------------------------------------------- map helpers
def inb(p):
    return 0 <= p[0] < COLS and 0 <= p[1] < ROWS


def neighbors(p):  # fixed order: up, down, left, right
    c, r = p
    return [(c, r - 1), (c, r + 1), (c - 1, r), (c + 1, r)]


class Unit:
    def __init__(self, name, team, hp, move, pos, num, color, table=None, boss=False, kind=None, atk_high=(6, 3), blk_high=(6, 3)):
        self.name, self.team, self.hp, self.max_hp = name, team, hp, hp
        self.move, self.pos, self.num, self.color = move, pos, num, color
        self.table, self.boss, self.kind = table, boss, kind   # kind: "attacker" or "blocker" for grunts
        self.atk_high, self.blk_high = atk_high, blk_high      # (die sides, highest roll that is High) for attack height / block height
        self.sup, self.acted = 0, False
        self.potions = START_POTIONS if team == "hero" else 0
        self.awake = not boss          # the Boss stays put until a hero attacks it


class Game:
    def __init__(self, rng=None, show_help=True, show_title=True):
        self.rng = rng or random.Random()
        self.fonts = {}
        self.show_help = show_help
        self.title = show_title          # simple title screen, shown once at launch
        self.anim = None                 # unit movement animation in progress
        self.new_battle()

    def spawn_positions(self):
        """Random starts: heroes side by side in the first two columns; grunts in the right half
        on tiles no hero can reach to attack on turn 1 (a hero moves up to 3, then fights next to it)."""
        rng = self.rng
        pairs = [((c, r), (c, r + 1)) for c in (0, 1) for r in range(ROWS - 1)] + [((0, r), (1, r)) for r in range(ROWS)]
        heroes = list(rng.choice(pairs))
        rng.shuffle(heroes)
        danger = set()
        for start in heroes:
            seen, q = {start: 0}, deque([start])
            while q:
                p = q.popleft()
                if seen[p] >= HERO_MOVE:
                    continue
                for n in neighbors(p):
                    if inb(n) and n not in seen:
                        seen[n] = seen[p] + 1
                        q.append(n)
            for p in seen:
                danger.add(p)
                danger.update(n for n in neighbors(p) if inb(n))
        pool = [(c, r) for c in range(GRUNT_MIN_COL, COLS) for r in range(ROWS)
                if (c, r) not in danger and (c, r) != BOSS_START]
        return heroes, rng.sample(pool, 4)

    def new_battle(self):
        hero_tiles, grunt_tiles = self.spawn_positions()
        self.units = [
            Unit("Black Bro", "hero", 150, HERO_MOVE, hero_tiles[0], 1, (40, 40, 48)),
            Unit("White Bro", "hero", 150, HERO_MOVE, hero_tiles[1], 2, (235, 235, 240)),
        ]
        for i, (kind, pos) in enumerate(zip(["attacker", "blocker", "attacker", "blocker"], grunt_tiles), 1):
            atk = kind == "attacker"
            self.units.append(Unit(f"{'Attack' if atk else 'Block'} Grunt {i}", "enemy", 40, 3, pos, i,
                                   (210, 140, 50) if atk else (90, 150, 170),
                                   ATTACKER_TABLE if atk else BLOCKER_TABLE, kind=kind,
                                   atk_high=(6, 4) if atk else (6, 3), blk_high=(6, 3) if atk else (6, 2)))   # habits: Attack Grunts mostly High, Block Grunts mostly Low blocks
        self.units.append(Unit("Boss", "enemy", 200, 2, BOSS_START, 5, (190, 50, 50), BOSS_TABLE, boss=True,
                               atk_high=(10, 7), blk_high=(10, 7)))   # the Boss favors High: D10, 1-7 High
        self.turn, self.state, self.sel = 1, "hero_select", None
        self.reach, self.targets, self.fight, self.queue = {}, [], None, []
        self.timer, self.result, self.resume = 0.0, None, "hero_select"
        self.help, self.origin, self.anim = self.show_help, None, None   # help = combat overview screen
        self.msg = "Hero phase: click a hero to select it."

    # ---- queries
    def unit_at(self, p):
        return next((u for u in self.units if u.pos == p), None)

    def heroes(self):
        return [u for u in self.units if u.team == "hero"]

    def enemies(self):
        return [u for u in self.units if u.team == "enemy"]

    def reachable(self, u):
        seen, order, q = {u.pos: 0}, [u.pos], deque([u.pos])
        while q:
            p = q.popleft()
            if seen[p] >= u.move:
                continue
            for n in neighbors(p):
                if not inb(n) or n in seen:
                    continue
                o = self.unit_at(n)
                if o and o.team != u.team:
                    continue                     # enemies block; allies can be passed through
                seen[n] = seen[p] + 1
                order.append(n)
                q.append(n)
        ends = [p for p in order if p == u.pos or not self.unit_at(p)]
        return seen, ends

    def adj_dist(self, hero):
        """Steps from every tile to a tile next to `hero` (heroes block, robots do not)."""
        dist, q = {}, deque()
        for n in neighbors(hero.pos):
            if inb(n) and not (self.unit_at(n) and self.unit_at(n).team == "hero"):
                dist[n] = 0
                q.append(n)
        while q:
            p = q.popleft()
            for n in neighbors(p):
                o = self.unit_at(n)
                if inb(n) and n not in dist and not (o and o.team == "hero"):
                    dist[n] = dist[p] + 1
                    q.append(n)
        return dist

    # ---- hero phase
    def click_tile(self, pos):
        if self.state == "hero_select":
            u = self.unit_at(pos)
            if u and u.team == "hero" and not u.acted:
                self.sel, self.origin = u, u.pos
                self.reach, _ = self.reachable(u)
                self.state = "hero_move"
                self.msg = f"{u.name}: click a blue tile to move, or your own tile to stay. Esc to cancel."
        elif self.state == "hero_move":
            u = self.sel
            _, ends = self.reachable(u)
            o = self.unit_at(pos)
            if pos in ends:
                old = u.pos
                if pos != old:
                    self.anim = {"unit": u, "path": self.find_path(u, old, pos), "t": 0.0, "then": None}
                u.pos = pos                  # tentative: the move is final only when the player commits
                self.targets = [x for x in self.enemies() if x.pos in neighbors(u.pos)]
                self.state = "hero_menu"
                self.msg = f"{u.name}: choose Fight, Wait or Potion, or Cancel move."
            elif o and o.team == "hero" and not o.acted and o is not u:
                self.sel, self.state = None, "hero_select"
                self.click_tile(pos)
        elif self.state == "hero_target":
            o = self.unit_at(pos)
            if o in self.targets:
                self.start_fight(self.sel, o, initiator=self.sel)

    def cancel(self):
        if self.state == "hero_move":
            self.sel, self.state = None, "hero_select"
            self.msg = "Hero phase: click a hero to select it."
        elif self.state == "hero_target":
            self.state = "hero_menu"
            self.msg = f"{self.sel.name}: choose Fight, Wait or Potion, or Cancel move."
        elif self.state == "hero_menu":
            u = self.sel
            u.pos, self.targets, self.anim = self.origin, [], None   # no animation: the hero just reappears
            self.reach, _ = self.reachable(u)
            self.state = "hero_move"
            self.msg = f"{u.name}: move cancelled. Pick another tile, or Esc to deselect."
        elif self.state == "fight":
            self.set_menu("main")

    def finish_activation(self, u):
        u.acted = True
        self.sel, self.targets, self.state, self.anim = None, [], "hero_select", None
        if all(h.acted for h in self.heroes()):
            self.start_enemy_phase()
        else:
            self.msg = "Hero phase: click a hero to select it."

    def use_potion(self):
        u = self.sel
        if self.state == "hero_menu" and u and u.potions > 0 and u.hp < u.max_hp:
            healed = min(POTION_HEAL, u.max_hp - u.hp)
            u.hp += healed
            u.potions -= 1
            self.finish_activation(u)        # drinking a potion commits the move and ends the activation
            if self.state == "hero_select":
                self.msg = f"{u.name} drank a potion (+{healed} HP). Hero phase: click a hero."

    def wait(self):
        if self.state == "hero_menu":
            self.finish_activation(self.sel)  # Wait commits the move

    def hero_menu_items(self):
        u = self.sel
        return [("Fight (F)", self.fight_action, bool(self.targets)),
                ("Wait (W)", self.wait, True),
                (f"Potion (P) x{u.potions}", self.use_potion, u.potions > 0 and u.hp < u.max_hp),
                ("Cancel move (Esc)", self.cancel, True)]

    def fight_action(self):
        if self.state == "hero_menu" and self.targets:
            if len(self.targets) == 1:
                self.start_fight(self.sel, self.targets[0], initiator=self.sel)
            else:
                self.state = "hero_target"
                self.msg = f"{self.sel.name}: click a red enemy to fight. Esc to go back."

    def find_path(self, u, a, b):
        """Shortest tile-by-tile path (up, down, left, right) from a to b, following the movement rules."""
        prev, q = {a: None}, deque([a])
        while q:
            p = q.popleft()
            if p == b:
                break
            for n in neighbors(p):
                if not inb(n) or n in prev:
                    continue
                o = self.unit_at(n)
                if o and o.team != u.team:
                    continue                 # enemies block; allies can be passed through
                prev[n] = p
                q.append(n)
        if b not in prev:
            return [b]
        path = [b]
        while prev[path[-1]] is not None:
            path.append(prev[path[-1]])
        return path[::-1]

    def unit_center(self, u):
        a = self.anim
        if a and a["unit"] is u:
            f = min(a["t"] / STEP_TIME, len(a["path"]) - 1)
            i = min(int(f), len(a["path"]) - 2)
            (x0, y0), (x1, y1) = self.tile_center(*a["path"][i]), self.tile_center(*a["path"][i + 1])
            return int(x0 + (x1 - x0) * (f - i)), int(y0 + (y1 - y0) * (f - i))
        return self.tile_center(*u.pos)

    def unit_row(self, u):
        return self.unit_center(u)[1]

    def hero_menu_rect(self, i):
        return pygame.Rect(835 + (i % 2) * 210, 574 + (i // 2) * 54, 200, 46)

    def start_rect(self):
        return pygame.Rect(W // 2 - 190, 400, 380, 90)

    def help_rect(self):
        return pygame.Rect(790, 12, 100, 42)

    def can_open_help(self):
        return self.state in ("hero_select", "hero_move", "hero_menu", "hero_target")

    def end_hero_phase(self):
        if self.state in ("hero_select", "hero_move"):
            self.sel = None
            self.start_enemy_phase()

    # ---- enemy phase
    def start_enemy_phase(self):
        self.state, self.timer = "enemy_phase", 0.7
        self.queue = sorted(self.enemies(), key=lambda e: e.num)
        self.msg = "Enemy phase..."

    def update(self, dt):
        if self.anim:                        # a unit is sliding along its path
            a = self.anim
            a["t"] += dt
            if a["t"] >= (len(a["path"]) - 1) * STEP_TIME:
                self.anim = None
                if a["then"]:
                    a["then"]()
            return
        if self.state != "enemy_phase":
            return
        self.timer -= dt
        if self.timer > 0:
            return
        while self.queue and not self.queue[0] in self.units:
            self.queue.pop(0)
        if not self.queue:
            self.turn += 1
            for h in self.heroes():
                h.acted = False
            self.state, self.msg = "hero_select", f"Hero phase (turn {self.turn}): click a hero to select it."
            return
        e = self.queue.pop(0)
        if e.boss and not e.awake:
            self.timer = 0.05                # dormant Boss: no move, no fight
            return
        self.timer = 0.3
        old = e.pos
        target = self.enemy_move(e)

        def arrive():
            if target:
                self.msg = f"{e.name} attacks {target.name}!"
                self.start_fight(target, e, initiator=e)
        if e.pos != old:
            self.anim = {"unit": e, "path": self.find_path(e, old, e.pos), "t": 0.0, "then": arrive}
        else:
            arrive()

    def enemy_move(self, e):
        best = None
        for h in self.heroes():
            dm = self.adj_dist(h)
            key = (dm.get(e.pos, 999), h.hp, h.num)  # nearest, then lowest HP, then hero number
            if best is None or key < best[0]:
                best = (key, h, dm)
        if best is None:
            return None
        key, target, dm = best
        if key[0] > 0:
            _, ends = self.reachable(e)
            e.pos = min(ends, key=lambda p: dm.get(p, 999))  # first best tile in BFS (up, down, left, right) order
        return target if target.pos in neighbors(e.pos) else None

    # ---- fights
    def start_fight(self, hero, enemy, initiator):
        if initiator.team == "hero" and enemy.boss:
            enemy.awake = True               # attacking the Boss wakes it for good
        self.resume = "enemy_phase" if initiator.team == "enemy" else "hero_select"
        self.fight = {"hero": hero, "enemy": enemy, "init": initiator, "ex": 1,
                      "phase": "choose", "menu": "main", "last": None}
        self.state = "fight"

    def set_menu(self, m):
        if self.fight and self.fight["phase"] == "choose":
            self.fight["menu"] = m

    def choose(self, act):
        f = self.fight
        if not f or f["phase"] != "choose":
            return
        h, e = f["hero"], f["enemy"]
        if act.kind == "super":
            if h.sup < SUPER_MAX:
                return
            h.sup = 0
            res, roll, eres, eact, luck = resolve(act, None, None, None), None, None, None, None
        else:
            roll, eres, eact = roll_enemy(e, self.rng)
            luck = self.rng.randint(1, 20)
            res = resolve(act, luck, eact, eres)
        e.hp = max(0, e.hp - res["ed"])
        h.hp = max(0, h.hp - res["hd"])
        h.sup = min(SUPER_MAX, h.sup + res["sup"])
        f["last"] = {"res": res, "act": act, "eact": eact, "eres": eres, "roll": roll, "luck": luck}
        f["phase"] = "reveal"

    def advance(self):
        f = self.fight
        if not f or f["phase"] != "reveal":
            return
        h, e = f["hero"], f["enemy"]
        if h.hp <= 0 or e.hp <= 0 or f["ex"] >= EXCHANGES:
            self.end_fight()
        else:
            f["ex"] += 1
            f["phase"], f["menu"] = "choose", "main"

    def end_fight(self):
        f = self.fight
        h, e = f["hero"], f["enemy"]
        for u in (h, e):
            if u.hp <= 0 and u in self.units:
                self.units.remove(u)
        self.fight = None
        if not any(u.boss for u in self.enemies()):
            return self.over(True)          # boss defeated: win, even if the last hero fell too
        if not self.heroes():
            return self.over(False)
        self.state = self.resume
        if f["init"].team == "hero":
            self.finish_activation(f["init"]) if f["init"] in self.units else self.after_hero_loss()
        else:
            self.timer = 0.5
            self.msg = "Enemy phase..."

    def after_hero_loss(self):
        self.sel, self.targets, self.state = None, [], "hero_select"
        if all(h.acted for h in self.heroes()):
            self.start_enemy_phase()

    def over(self, win):
        self.state, self.result = "over", win
        self.msg = "Press R to restart."

    # ---- input
    def handle_event(self, ev):
        if self.title:                       # title screen: Start Game opens the combat overview
            if (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and self.start_rect().collidepoint(ev.pos)) or \
               (ev.type == pygame.KEYDOWN and ev.key in (pygame.K_RETURN, pygame.K_SPACE)):
                self.title = False
            return
        if self.help:                        # the combat overview closes on any key or click
            if ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                self.help = False
            return
        if self.anim:                        # units are moving: ignore input
            return
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_r:
                self.new_battle()
            elif ev.key == pygame.K_h and self.can_open_help():
                self.help = True
            elif ev.key == pygame.K_ESCAPE:
                self.cancel()
            elif ev.key in (pygame.K_SPACE, pygame.K_RETURN):
                self.advance()
            elif ev.key == pygame.K_e:
                self.end_hero_phase()
            elif ev.key == pygame.K_f:
                self.fight_action()
            elif ev.key == pygame.K_w:
                self.wait()
            elif ev.key == pygame.K_p:
                self.use_potion()
            elif self.state == "fight" and self.fight["phase"] == "choose" and pygame.K_1 <= ev.key <= pygame.K_6:
                btns = self.fight_buttons()
                i = ev.key - pygame.K_1
                if i < len(btns) and btns[i][2]:
                    btns[i][1]()
        elif ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button == 3:
                return self.cancel()
            if ev.button != 1:
                return
            if self.state == "fight":
                if self.fight["phase"] == "reveal":
                    return self.advance()
                for i, (lab, cb, en) in enumerate(self.fight_buttons()):
                    if en and self.btn_rect(i).collidepoint(ev.pos):
                        return cb()
                return
            if self.help_rect().collidepoint(ev.pos) and self.can_open_help():
                self.help = True
                return
            if self.end_rect().collidepoint(ev.pos):
                return self.end_hero_phase()
            if self.state == "hero_menu":
                for i, (lab, cb, en) in enumerate(self.hero_menu_items()):
                    if self.hero_menu_rect(i).collidepoint(ev.pos):
                        return cb() if en else None
            t = self.tile_at(ev.pos)
            if t:
                self.click_tile(t)

    def fight_buttons(self):
        f, out = self.fight, []
        h, m = f["hero"], f["menu"]

        def add(label, cb, en=True):
            out.append((label, cb, en))
        if m == "main":
            add("Attack", lambda: self.set_menu("attack"))
            add("Throw", lambda: self.set_menu("throw"))
            add("Block", lambda: self.set_menu("block"))
            add(f"SUPER ({h.sup}/{SUPER_MAX})", lambda: self.choose(Act("super")), h.sup >= SUPER_MAX)
        elif m == "attack":
            for lab, hh, ss in (("Quick Overhead", "high", "quick"), ("Heavy Overhead", "high", "heavy"),
                                ("Crouching (Low)", "low", "quick"), ("Low Heavy", "low", "heavy")):
                add(lab, lambda hh=hh, ss=ss: self.choose(Act("attack", hh, ss)))
            add("Back", lambda: self.set_menu("main"))
        elif m == "throw":
            add("Throw (15)", lambda: self.choose(Act("throw")))
            add("Command Throw (28)", lambda: self.choose(Act("throw", command=True)))
            add("Back", lambda: self.set_menu("main"))
        elif m == "block":
            add("Block High", lambda: self.choose(Act("block", "high")))
            add("Block Low", lambda: self.choose(Act("block", "low")))
            add("Back", lambda: self.set_menu("main"))
        return out

    # ---- geometry
    def tile_origin(self, c, r):
        return OX + c * TW + (ROWS - 1 - r) * SK, OY + r * TH

    def tile_center(self, c, r):
        x, y = self.tile_origin(c, r)
        return x + TW // 2 + SK // 2, y + TH // 2

    def tile_at(self, pos):
        mx, my = pos
        r = (my - OY) // TH
        if not 0 <= r < ROWS:
            return None
        yf = (my - OY - r * TH) / TH
        c = int((mx - (OX + (ROWS - 1 - r) * SK + SK * (1 - yf))) // TW)
        return (c, r) if 0 <= c < COLS else None

    def btn_rect(self, i):
        return pygame.Rect(40 + i * 242, 590, 232, 70)

    def end_rect(self):
        return pygame.Rect(1090, 12, 170, 42)



    # ---- drawing
    def font(self, size):
        if size not in self.fonts:
            self.fonts[size] = pygame.font.Font(None, size)
        return self.fonts[size]

    def text(self, s, size, pos, color=(235, 235, 240), center=False, surf=None):
        img = self.font(size).render(s, True, color)
        r = img.get_rect(center=pos) if center else img.get_rect(topleft=pos)
        (surf or self.screen).blit(img, r)

    def button(self, rect, label, enabled=True, hot=False, size=28):
        col = (70, 90, 140) if enabled else (50, 50, 60)
        if enabled and rect.collidepoint(pygame.mouse.get_pos()):
            col = (100, 125, 190)
        pygame.draw.rect(self.screen, col, rect, border_radius=8)
        pygame.draw.rect(self.screen, (200, 200, 220) if enabled else (90, 90, 100), rect, 2, border_radius=8)
        self.text(label, size, rect.center, (255, 255, 255) if enabled else (130, 130, 140), center=True)

    def bar(self, x, y, w, hp, mx, color):
        pygame.draw.rect(self.screen, (30, 30, 36), (x, y, w, 16))
        pygame.draw.rect(self.screen, color, (x, y, int(w * hp / mx), 16))
        pygame.draw.rect(self.screen, (220, 220, 230), (x, y, w, 16), 2)

    def draw(self, screen):
        self.screen = screen
        if self.title:
            return self.draw_title()
        if self.state == "fight":
            self.draw_fight()
        else:
            self.draw_map()
        if self.help:
            self.draw_help()

    def draw_title(self):
        self.screen.fill((18, 14, 30))
        self.text("Strategy SRPG Game Prototype", 84, (W // 2, 280), (255, 210, 90), center=True)
        self.button(self.start_rect(), "Start Game", True, size=46)

    def draw_map(self):
        s = self.screen
        s.fill((24, 22, 34))
        pygame.draw.rect(s, (40, 36, 58), (0, 0, W, 64))
        self.text("SRPG BEAT-EM-UP  (prototype, rules v0.6 draft)", 32, (20, 18))
        phase = "ENEMY PHASE" if self.state == "enemy_phase" else "HERO PHASE"
        self.text(f"{phase}   Turn {self.turn}", 30, (540, 20), (255, 210, 90))
        self.button(self.help_rect(), "Help (H)", self.can_open_help())
        self.button(self.end_rect(), "End Phase (E)", self.state in ("hero_select", "hero_move"))
        self.text(self.msg, 30, (40, 84), (200, 220, 255))
        hover = self.tile_at(pygame.mouse.get_pos())
        ends = self.reachable(self.sel)[1] if self.state == "hero_move" else []
        for r in range(ROWS):
            for c in range(COLS):
                x, y = self.tile_origin(c, r)
                pts = [(x, y + TH), (x + TW, y + TH), (x + TW + SK, y), (x + SK, y)]
                col = (58, 62, 84) if (c + r) % 2 else (48, 52, 74)
                if (c, r) in ends:
                    col = (60, 110, 200)
                if self.state in ("hero_menu", "hero_target") and not self.anim and any(t.pos == (c, r) for t in self.targets):
                    col = (190, 60, 60)
                if hover == (c, r):
                    col = tuple(min(255, v + 35) for v in col)
                pygame.draw.polygon(s, col, pts)
                pygame.draw.polygon(s, (20, 20, 30), pts, 2)
        if self.state == "hero_move" and hover in ends and hover != self.sel.pos:
            cx, cy = self.tile_center(*hover)    # preview of where the hero would stand
            pygame.draw.ellipse(s, (255, 220, 80), (cx - 24, cy + 6, 48, 18), 3)
        for u in sorted(self.units, key=self.unit_row):
            self.draw_unit(u)
        self.draw_card(hover)
        if self.state == "hero_menu" and not self.anim:
            for i, (lab, cb, en) in enumerate(self.hero_menu_items()):
                self.button(self.hero_menu_rect(i), lab, en)
        if self.state == "over":
            ov = pygame.Surface((W, H), pygame.SRCALPHA)
            ov.fill((0, 0, 0, 170))
            s.blit(ov, (0, 0))
            self.text("VICTORY! The boss is down." if self.result else "DEFEAT... all heroes are down.", 64,
                      (W // 2, H // 2 - 20), (120, 255, 140) if self.result else (255, 110, 110), center=True)
            self.text("Press R to restart", 36, (W // 2, H // 2 + 40), center=True)

    def wrap(self, text, size, width):
        font, lines, cur = self.font(size), [], ""
        for w in text.split():
            t = (cur + " " + w).strip()
            if font.size(t)[0] <= width:
                cur = t
            else:
                lines.append(cur)
                cur = w
        return lines + [cur]

    def draw_help(self):
        s = self.screen
        s.fill((18, 14, 30))
        self.text("HOW COMBAT WORKS", 60, (W // 2, 44), (255, 210, 90), center=True)
        self.text("A fight is 3 exchanges. Each exchange, you pick one move.", 32, (W // 2, 94), center=True)
        nodes = {"ATTACK": ((300, 200), (190, 80, 60)), "THROW": ((480, 440), (60, 140, 80)), "BLOCK": ((120, 440), (60, 90, 190))}
        cen = (300, 360)
        for a, b in (("ATTACK", "THROW"), ("THROW", "BLOCK"), ("BLOCK", "ATTACK")):
            (ax, ay), (bx, by) = nodes[a][0], nodes[b][0]
            d = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
            ux, uy = (bx - ax) / d, (by - ay) / d
            p1, p2 = (ax + ux * 92, ay + uy * 50), (bx - ux * 92, by - uy * 50)
            pygame.draw.line(s, (240, 240, 250), p1, p2, 5)
            px, py = -uy, ux
            tip = (p2[0] + ux * 4, p2[1] + uy * 4)
            pygame.draw.polygon(s, (240, 240, 250), [tip, (tip[0] - ux * 22 + px * 11, tip[1] - uy * 22 + py * 11),
                                                       (tip[0] - ux * 22 - px * 11, tip[1] - uy * 22 - py * 11)])
            mx, my = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
            ox, oy = mx - cen[0], my - cen[1]
            od = (ox * ox + oy * oy) ** 0.5
            self.text("beats", 28, (mx + ox / od * 34, my + oy / od * 34), (255, 230, 150), center=True)
        for name, ((x, y), col) in nodes.items():
            r = pygame.Rect(0, 0, 170, 62)
            r.center = (x, y)
            pygame.draw.rect(s, col, r, border_radius=12)
            pygame.draw.rect(s, (240, 240, 250), r, 3, border_radius=12)
            self.text(name, 38, r.center, (255, 255, 255), center=True)
        self.text("Attack beats Throw.  Throw beats Block.  Block beats Attack.", 26, (300, 540), (255, 230, 150), center=True)
        tips = ["Attacks are High or Low, and Quick or Heavy. Quick beats Heavy. Same speed hits both fighters.",
                "High attacks are Overheads. A High block stops Overheads but loses to Low attacks. A Low block stops Low attacks but loses to Overheads. Guess right!",
                "Command Throw hits hard and beats Heavy attacks, but loses to Quick ones.",
                "Enemies roll dice to pick their moves. Hover over an enemy to see how often it attacks, blocks or throws, and which heights it favors.",
                "Good blocks charge your Super meter. At 3, your Super is a guaranteed 60 damage.",
                "Roll a 20 on your luck die for a critical hit (x1.5 damage)."]
        y = 150
        for tip in tips:
            lines = self.wrap(tip, 28, 560)
            pygame.draw.circle(s, (255, 210, 90), (650, y + 11), 5)
            for ln in lines:
                self.text(ln, 28, (672, y), (235, 235, 245))
                y += 30
            y += 16
        self.text("Click or press any key to start.   (Press H to read this again.)", 30, (W // 2, 676), (200, 200, 220), center=True)

    def draw_unit(self, u):
        cx, cy = self.unit_center(u)
        s = self.screen
        big = 1.25 if u.boss else 1.0
        body = pygame.Rect(0, 0, int(40 * big), int(48 * big))
        body.midbottom = (cx, cy + 22)
        if self.state == "hero_move" and u is self.sel:
            pygame.draw.ellipse(s, (255, 220, 80), body.inflate(20, 14).move(0, 14), 3)
        pygame.draw.rect(s, u.color, body, border_radius=8)
        pygame.draw.rect(s, (15, 15, 20), body, 2, border_radius=8)
        head = (cx, body.top - 6)
        pygame.draw.circle(s, (230, 190, 150) if u.team == "hero" else (160, 170, 180), head, int(11 * big))
        if u.team == "enemy":
            pygame.draw.line(s, (200, 200, 210), (cx, head[1] - 10), (cx, head[1] - 20), 2)
        tcol = (20, 20, 20) if u.color[0] > 200 else (255, 255, 255)
        tag = f"H{u.num}" if u.team == "hero" else (f"{u.kind[0].upper()}{u.num}" if u.kind else str(u.num))
        self.text(tag, 26, body.center, tcol, center=True)
        self.bar(cx - 26, body.bottom + 3, 52, u.hp, u.max_hp, (80, 220, 110) if u.team == "hero" else (230, 90, 90))
        if u.team == "hero" and u.acted:
            self.text("done", 20, (cx, body.top - 28), (170, 170, 180), center=True)

    def card_lines(self, u):
        lines = [f"{u.name}   HP {u.hp}/{u.max_hp}   Move {u.move}"]
        if u.team == "hero":
            lines.append(f"Super meter {u.sup}/{SUPER_MAX}    Potions {u.potions}")
        else:
            p = table_pct(u.table)
            lines.append("Tendencies: " + "  ".join(f"{k.title()} {p[k]}%" for k in ("attack", "block", "throw", "crit") if k in p))
            lines.append(self.height_line(u))
        if u.boss and not u.awake:
            lines[0] += "   Won't move until engaged."
        return lines

    def height_line(self, u):
        a, b = round(u.atk_high[1] / u.atk_high[0] * 100), round(u.blk_high[1] / u.blk_high[0] * 100)
        return f"Heights: attacks High {a}% / Low {100 - a}%    blocks High {b}% / Low {100 - b}%"

    def draw_card(self, hover):
        s = self.screen
        pygame.draw.rect(s, (36, 34, 52), (30, 560, W - 60, 140), border_radius=10)
        u = self.unit_at(hover) if hover else None
        u = u or self.sel
        if u:
            for i, ln in enumerate(self.card_lines(u)):
                self.text(ln, 32 if i == 0 else 27, (50, 572 + i * 32))
        else:
            self.text("Hover a unit to see its info card.", 28, (50, 578), (150, 150, 170))
        self.text("Click = select / move    F fight   W wait   P potion   Esc cancel   H help   E end phase   R restart",
                  22, (50, 672), (150, 150, 175))

    def draw_fighter(self, u, cx, flip=False):
        s, base = self.screen, 470
        big = 1.5 if u.boss else 1.0
        col = u.color
        if u.team == "hero":
            pygame.draw.rect(s, col, (cx - 40, base - 190, 80, 110), border_radius=10)
            pygame.draw.circle(s, (230, 190, 150), (cx, base - 220), 36)
            pygame.draw.rect(s, (30, 30, 50), (cx - 34, base - 82, 28, 82))
            pygame.draw.rect(s, (30, 30, 50), (cx + 6, base - 82, 28, 82))
            pygame.draw.rect(s, (15, 15, 20), (cx - 40, base - 190, 80, 110), 3, border_radius=10)
        else:
            w = int(110 * big)
            pygame.draw.rect(s, col, (cx - w // 2, int(base - 200 * big), w, int(120 * big)), border_radius=8)
            pygame.draw.rect(s, tuple(min(255, v + 40) for v in col), (cx - w // 2 + 8, int(base - 270 * big), w - 16, int(66 * big)), border_radius=6)
            pygame.draw.rect(s, (255, 230, 80), (cx - w // 4, int(base - 245 * big), w // 2, 10))
            pygame.draw.line(s, (200, 200, 210), (cx, int(base - 270 * big)), (cx, int(base - 295 * big)), 4)
            pygame.draw.rect(s, (40, 40, 56), (cx - w // 2 + 10, int(base - 80 * big), 30, int(80 * big)))
            pygame.draw.rect(s, (40, 40, 56), (cx + w // 2 - 40, int(base - 80 * big), 30, int(80 * big)))

    def draw_fight(self):
        s, f = self.screen, self.fight
        h, e = f["hero"], f["enemy"]
        s.fill((30, 14, 40))
        pygame.draw.rect(s, (60, 30, 70), (0, 470, W, 90))
        pygame.draw.line(s, (255, 120, 200), (0, 470), (W, 470), 3)
        self.text(f"FIGHT!   Exchange {f['ex']} of {EXCHANGES}", 48, (W // 2, 30), (255, 210, 90), center=True)
        self.text(f"{h.name}", 34, (80, 70))
        self.bar(80, 105, 420, h.hp, h.max_hp, (80, 220, 110))
        self.text(f"{h.hp}/{h.max_hp}", 26, (510, 104))
        for i in range(SUPER_MAX):
            pygame.draw.rect(s, (255, 200, 60) if i < h.sup else (60, 56, 76), (80 + i * 34, 130, 28, 14), border_radius=4)
        self.text("SUPER", 22, (80 + SUPER_MAX * 34 + 6, 128), (255, 200, 60))
        self.text(f"{e.name}", 34, (800, 70))
        self.bar(780, 105, 420, e.hp, e.max_hp, (230, 90, 90))
        self.text(f"{e.hp}/{e.max_hp}", 26, (1210, 104))
        self.draw_fighter(h, 300)
        self.draw_fighter(e, 980)
        last = f["last"]
        if f["phase"] == "reveal" and last:
            res = last["res"]
            lines = [f"You: {last['act'].label()}" + ("   (luck die 20!)" if last["luck"] == 20 else "")]
            if last["roll"] is not None:
                lines.append("Enemy: " + last["eact"].label() + f"   (D20 {last['roll']})")
            lines += res["text"]
            for i, ln in enumerate(lines):
                self.text(ln, 30 if i < 2 else 28, (W // 2, 190 + i * 34), (255, 255, 255) if i < 2 else (255, 230, 150), center=True)
            if res["ed"]:
                self.text(f"-{res['ed']}", 72, (980, 190), (255, 90, 90), center=True)
            if res["hd"]:
                self.text(f"-{res['hd']}", 72, (300, 190), (255, 90, 90), center=True)
            if res["sup"]:
                self.text(f"+{res['sup']} Super", 44, (300, 250), (255, 200, 60), center=True)
            self.text("Click or press Space to continue", 30, (W // 2, 560), (200, 200, 220), center=True)
        else:
            self.text("Choose your move (click or press 1-4):", 30, (W // 2, 190), center=True)
            self.text("Enemy: " + "  ".join(f"{k.title()} {v}%" for k, v in table_pct(e.table).items()), 24,
                      (W // 2, 230), (170, 170, 200), center=True)
            self.text(self.height_line(e), 24, (W // 2, 258), (170, 170, 200), center=True)
            for i, (lab, cb, en) in enumerate(self.fight_buttons()):
                self.button(self.btn_rect(i), f"{i + 1}. {lab}", en)


# ---------------------------------------------------------------- self test
def game_tests():
    g = Game(random.Random(1), show_help=False)
    assert Game(show_help=True).help and not g.help
    boss = next(u for u in g.enemies() if u.boss)
    assert boss.hp == 200 and not boss.awake and all(h.hp == 150 for h in g.heroes())
    assert all(u.hp == 40 for u in g.enemies() if not u.boss) and SUPER_MAX == 3
    for u in g.enemies():
        want = ((6, 4), (6, 3)) if u.kind == "attacker" else ((6, 3), (6, 2)) if u.kind == "blocker" else ((10, 7), (10, 7))
        assert (u.atk_high, u.blk_high) == want, (u.name, u.atk_high, u.blk_high)
    kinds = sorted(u.kind for u in g.enemies() if not u.boss)
    assert kinds == ["attacker", "attacker", "blocker", "blocker"], kinds
    assert all(u.table is (ATTACKER_TABLE if u.kind == "attacker" else BLOCKER_TABLE) for u in g.enemies() if not u.boss)

    def run_enemy_phase():
        n = 0
        while g.state in ("enemy_phase", "fight") and n < 2000:
            n += 1
            if g.state == "fight":
                g.choose(Act("block", "high")) if g.fight["phase"] == "choose" else g.advance()
            else:
                g.update(1.0)
        assert g.state in ("hero_select", "over") and g.anim is None
    start = boss.pos
    g.end_hero_phase()
    run_enemy_phase()
    assert boss.pos == start and not boss.awake, "dormant boss moved"
    h = g.heroes()[0]
    h.hp = 100
    g.click_tile(h.pos)
    g.click_tile(h.pos)                      # select, then stay in place
    assert g.state == "hero_menu"
    g.use_potion()
    assert h.hp == 140 and h.potions == 1 and h.acted, (h.hp, h.potions)
    g.state, g.sel = "hero_menu", h
    g.use_potion()
    assert h.hp == 150 and h.potions == 0
    g.fight, g.state = None, "hero_select"
    g.start_fight(h, boss, h)
    assert boss.awake
    g.fight, g.state = None, "hero_select"
    for x in g.heroes():
        x.acted = False
    g.end_hero_phase()
    run_enemy_phase()
    assert boss.pos != start, "awake boss did not move"
    g2 = Game(random.Random(2), show_help=False)
    u = g2.heroes()[0]
    home = u.pos
    g2.click_tile(u.pos)
    tile = next(p for p in g2.reachable(u)[1] if p != home)
    g2.click_tile(tile)
    assert g2.state == "hero_menu" and u.pos == tile and not u.acted
    g2.cancel()
    assert u.pos == home and g2.state == "hero_move"
    g2.click_tile(tile)
    g2.wait()
    assert u.acted and u.pos == tile
    # random starts follow the placement rules
    for seed in range(300):
        gx = Game(random.Random(seed), show_help=False)
        hs = gx.heroes()
        assert all(h.pos[0] in (0, 1) for h in hs), (seed, hs[0].pos, hs[1].pos)
        assert sum(abs(a - b) for a, b in zip(hs[0].pos, hs[1].pos)) == 1
        assert len({x.pos for x in gx.units}) == len(gx.units)
        for en in gx.enemies():
            if en.boss:
                assert en.pos == BOSS_START
                continue
            assert en.pos[0] >= GRUNT_MIN_COL
            for h in hs:
                _, ends = gx.reachable(h)
                assert not any(n in ends for n in neighbors(en.pos)), (seed, h.pos, en.pos)
    # Fight button: inactive with no enemy next to the hero, one target starts the fight, two targets ask
    gf = Game(random.Random(5), show_help=False)
    hf, e1, e2 = gf.heroes()[0], gf.enemies()[0], gf.enemies()[1]
    gf.click_tile(hf.pos)
    gf.click_tile(hf.pos)
    assert gf.state == "hero_menu" and not gf.targets
    assert gf.hero_menu_items()[0][0].startswith("Fight") and not gf.hero_menu_items()[0][2]
    gf.cancel()
    gf.cancel()
    assert gf.state == "hero_select"
    free = [p for p in neighbors(hf.pos) if inb(p) and not gf.unit_at(p)]
    e1.pos, e2.pos = free[0], free[1]
    gf.click_tile(hf.pos)
    gf.click_tile(hf.pos)
    assert gf.targets == [e1, e2] and gf.hero_menu_items()[0][2]
    gf.fight_action()
    assert gf.state == "hero_target"
    gf.click_tile(e2.pos)
    assert gf.state == "fight" and gf.fight["enemy"] is e2
    # movement animation: tile by tile, no diagonals, then it ends
    ga = Game(random.Random(9), show_help=False)
    ha = ga.heroes()[0]
    ga.click_tile(ha.pos)
    far = next(p for p in ga.reachable(ha)[1] if abs(p[0] - ha.pos[0]) + abs(p[1] - ha.pos[1]) == 3)
    ga.click_tile(far)
    path = ga.anim["path"]
    assert len(path) == 4 and all(abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1 for a, b in zip(path, path[1:]))
    ga.update(1.0)
    assert ga.anim is None and ha.pos == far
    ga.cancel()
    assert ga.anim is None and ga.state == "hero_move" and ha.pos == ga.origin


def selftest():
    A = lambda *a, **k: Act(*a, **k)
    cases = [
        (A("attack", "high", "quick"), 10, A("throw"), "throw", (0, 10, 0)),
        (A("throw", command=True), 10, A("attack", "high", "heavy"), "attack", (0, 28, 0)),
        (A("throw", command=True), 10, A("attack", "low", "quick"), "attack", (10, 0, 0)),
        (A("block", "high"), 10, A("attack", "high", "quick"), "attack", (0, 0, 1)),
        (A("block", "low"), 10, A("attack", "high", "heavy"), "attack", (20, 0, 0)),
        (A("block", "high"), 10, A("attack", "low", "heavy"), "attack", (20, 0, 0)),
        (A("block", "high"), 20, A("attack", "high", "heavy"), "crit", (0, 0, 2)),
        (A("attack", "low", "heavy"), 20, A("block", "low"), "block", (0, 30, 0)),
        (A("attack", "low", "quick"), 10, A("attack", "low", "heavy"), "attack", (0, 10, 0)),
        (A("attack", "low", "quick"), 10, A("attack", "low", "quick"), "attack", (10, 10, 0)),
        (A("attack", "high", "quick"), 10, A("block", "low"), "block", (0, 10, 0)),
        (A("attack", "high", "heavy"), 10, A("block", "high"), "block", (0, 0, 0)),
        (A("attack", "low", "quick"), 10, A("block", "high"), "block", (0, 10, 0)),
        (A("throw"), 10, A("throw"), "throw", (0, 0, 0)),
        (A("attack", "high", "quick"), 20, A("attack", "low", "quick"), "crit", (30, 15, 0)),
        (A("attack", "high", "quick"), 10, A("attack", "low", "heavy"), "crit", (30, 0, 0)),
        (A("attack", "high", "quick"), 1, A("throw"), "throw", (0, 10, 0)),   # a luck die of 1 does nothing now
        (A("throw"), 20, A("block", "high"), "block", (0, 23, 0)),
    ]
    for h, luck, e, eres, (hd, ed, sup) in cases:
        o = resolve(h, luck, e, eres)
        got = (o["hd"], o["ed"], o["sup"])
        assert got == (hd, ed, sup), (h.label(), luck, e and e.label(), eres, got, (hd, ed, sup))
    o = resolve(A("super"), None, None, None)
    assert o["ed"] == 60 and o["hd"] == 0
    for tb in (ATTACKER_TABLE, BLOCKER_TABLE, BOSS_TABLE):
        assert sum(table_pct(tb).values()) == 100
    assert table_pct(ATTACKER_TABLE)["attack"] == 60 and table_pct(BLOCKER_TABLE)["block"] == 60
    assert all("fumble" not in table_pct(tb) and "crit" not in table_pct(tb) for tb in (ATTACKER_TABLE, BLOCKER_TABLE))
    assert table_pct(BOSS_TABLE)["crit"] == 10
    assert A("attack", "high", "quick").label() == "Quick Overhead" and A("attack", "high", "heavy").label() == "Heavy Overhead"
    assert A("attack", "low", "quick").label() == "Crouching Attack" and A("attack", "low", "heavy").label() == "Low Heavy Attack"
    game_tests()
    print(f"selftest OK ({len(cases) + 1} rule cases + game tests)")


def main():
    if "--selftest" in sys.argv:
        return selftest()
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else None
    pygame.init()
    screen = pygame.display.set_mode((W, H))
    pygame.display.set_caption("SRPG Beat-Em-Up prototype (rules v0.6 draft)")
    clock = pygame.time.Clock()
    game = Game(random.Random(seed))
    while True:
        dt = clock.tick(60) / 1000
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                pygame.quit()
                return
            game.handle_event(ev)
        game.update(dt)
        game.draw(screen)
        pygame.display.flip()


if __name__ == "__main__":
    main()
