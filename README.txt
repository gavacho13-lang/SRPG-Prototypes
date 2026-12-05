SRPG BEAT-EM-UP PROTOTYPE (rules v0.5)

Run from source
1. Install Python 3.9 or newer.
2. In this folder:  pip install -r requirements.txt   (installs pygame-ce, which works with the newest Python versions)
3. Start the game:  python main.py
   (On a Mac you can instead double-click "Play Game.command".)

Other commands
  python main.py --selftest   checks the fight rules (no window)
  python main.py --seed 42    repeatable dice

Controls
  Click a hero, then click a blue tile. The move is not final yet: a menu appears with
  Wait (W), Potion (P) and Cancel move (Esc). Click a red enemy to fight.
  In a fight: click a button or press 1-4. Click or Space to continue.
  H = how combat works    E = end hero phase    R = restart    Esc / right-click = cancel

Tuning
  The numbers at the top of main.py (DMG, SUPER_MAX, EXCHANGES, the tendency tables)
  and the Unit(...) lines in Game.new_battle (HP, movement, start tiles) are the
  quickest things to change while playtesting. RULES_CHANGES.txt logs every change.
