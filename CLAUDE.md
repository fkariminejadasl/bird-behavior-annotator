# Working notes

## The project

- bird-behavior-annotator: a web app that runs on the laptop, to annotate bird
  IMU data record by record, with a map, GPS plots and video.
- Used by the user and a few colleagues, each on their own computer (Windows,
  macOS, Linux). So it must install with pip: no Node.js, no shell scripts,
  JavaScript libraries shipped inside the package.
- The user is an AI specialist, not an app developer, and mostly does not
  review the code. The app must work, be tested, and be explained in plain
  words.
- `docs/design.md`: the approved design and the plan of sessions 0-8.
  `docs/status.md`: what is done and what comes next.

## Start of a session

- Read `docs/design.md` and `docs/status.md`. Do the next session named in
  `docs/status.md`, unless told otherwise.
- A session is 1-2 hours; the laptop may be shut down after it. End every
  session with a working app, `docs/status.md` updated (done, next, open
  points) and a commit message. If a session cannot be finished, stop at a
  working state and write in `docs/status.md` what is left.

## How to work

- Change only what was asked. Leave unrelated code, formatting, files and
  wording alone, even when something nearby looks improvable — mention it
  instead.
- Before returning a result, check it: run the tests, run the app, and verify
  every number against a computation. Say so when a claim is a guess.
- Ask before installing a package; once approved, add it to `pyproject.toml`
  with a short comment saying what it is for. The packages named in
  `docs/design.md` (Tools) are approved.
- Never overwrite or delete a file outside the repo without asking first. The
  data in `~/Downloads/bird/data` is kept as released: write dataset folders
  made while developing under `~/Downloads/bird/claude`, not next to the CSV.
- Call python and the tools by full path, `/home/fatemeh/miniconda3/envs/bba/bin/python`
  and so on, not `python` or `conda run -n bba`: VS Code puts one env's `bin`
  first on `PATH`, unknown to conda, so they can silently run the wrong env.
- The command line uses argparse, as birdapp does: colleagues run it with
  arguments. (The no-argparse rule of bird-behavior is for its scripts only.)
- Browser code: plain JavaScript files, no build step. Libraries go in
  `bird_behavior_annotator/static/vendor/`, with their version and licence
  noted in the README.

## How to write

- Explain short, in chat and in the docs. Plain words, short sentences. Spell
  out an acronym the first time. If a sentence needs re-reading, rewrite it.
- Use the words of the Terms table in `~/dev/bird-behavior/docs/descriptions.md`:
  record, fix, burst, bout, segment, window. A burst is all records of one fix,
  not 20 records (birdapp's README uses it for 20; do not copy that).
- Name the unit of every count (records, fixes, bursts, segments).
- Keep every document short; prefer a table or a bullet to a paragraph.
  Update the related docs in the same change: `README.md` (for users),
  `INSTALL.md`, `docs/status.md`, and `docs/design.md` when a design decision
  changes.

## Commits

- Never run `git commit`. Prepare the change and the message; the user commits.
- Always end a change with a ready-to-paste commit message covering everything
  still uncommitted (`git status`).
- Keep it short: a ~50-character imperative subject and a body of a few lines
  wrapped at 72. Say what changed and why. Never mention Claude or Claude Code
  (no attribution, no Co-Authored-By line, no tool names).
- Give the full commands in a copyable block: `git add` with the files named,
  then `git commit -m "..."`. So the message may not contain any of these four
  characters: `"` `'` backtick `$`.

## Format and check

After each change (the tools come with the `test` extra of `pyproject.toml`):

```bash
B=/home/fatemeh/miniconda3/envs/bba/bin
$B/black bird_behavior_annotator tests -l 88
$B/isort bird_behavior_annotator tests --profile black
$B/pyflakes bird_behavior_annotator tests
$B/pytest -q
```

## Workspace

- Scratch files: `~/Downloads/bird/claude`, not `/tmp` (wiped on shutdown).
  Clean up whatever is not worth keeping.
- Test data: the table in `docs/design.md`.
- Related repos, to read and reuse from, never to change:
  `~/dev/bird-behavior-map` (the old app: `make_data.py`, `ornitela.py`,
  `database.py`, `model.py` with `models/197_best.pth`) and
  `~/dev/bird-behavior` (the models; data rules in `docs/methods.md`).
