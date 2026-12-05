SRPG BEAT-EM-UP PROTOTYPE (rules v0.3)

Run from source
1. Install Python 3.9 or newer.
2. In this folder:  pip install -r requirements.txt   (installs pygame-ce, which works with the newest Python versions)
3. Start the game:  python main.py

Other commands
  python main.py --selftest   checks the fight rules (no window)
  python main.py --seed 42    repeatable dice

Controls
  Click a hero, click a blue tile to move, click a red enemy to fight (or Wait).
  In a fight: click a button or press 1-4. Click or Space to continue.
  Esc / right-click = cancel    P = potion (after selecting a hero)    E = end hero phase    W = wait    R = restart

Tuning
  The numbers at the top of main.py (DMG, SUPER_MAX, EXCHANGES, the tendency
  tables) and the Unit(...) lines in Game.new_battle (HP, movement, start tiles)
  are the quickest things to change while playtesting.
