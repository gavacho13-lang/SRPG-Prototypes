SRPG BEAT-EM-UP PROTOTYPE (rules v0.6 draft)

Run from source
1. Install Python 3.9 or newer.
2. In this folder:  pip install -r requirements.txt   (installs pygame-ce, which works with the newest Python versions)
3. Start the game:  python main.py
   (On a Mac you can instead double-click "Play Game.command".)

Other commands
  python main.py --selftest   checks the fight rules and game logic (no window)
  python main.py --seed 42    repeatable dice and starting positions

Controls
  Title screen: click Start Game (or press Enter), then read the combat overview and click to begin.
  Click a hero, then click a blue tile. The move is not final yet: a menu appears with
  Fight (F), Wait (W), Potion (P) and Cancel move (Esc). Fight needs an enemy next to the hero.
  If several enemies are next to the hero, click the red one you want after choosing Fight.
  In a fight: click a button or press 1-4. Click or Space to continue.
  H = how combat works    E = end hero phase    R = restart    Esc / right-click = cancel

Tuning
  The numbers at the top of main.py (DMG, SUPER_MAX, EXCHANGES, the tendency tables)
  and the Unit(...) lines in Game.new_battle (HP, movement) are the quickest things to
  change while playtesting. RULES_CHANGES.txt logs every change.
