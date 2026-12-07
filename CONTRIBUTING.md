# Contributing to Azathoth Tools

A tool here runs on someone else's machine, with their data. Each one says
exactly what it touches, and is trusted only as far as it has been
reviewed. Contributions keep both true.

## Getting Involved

- **Questions and ideas** go to Azathoth's
  [Discussions](https://github.com/EldritchInc/azathoth/discussions).
- **A bug in a tool** is an issue here, naming the tool, what you ran,
  and what it did.
- **A new tool** is a pull request that adds its folder (see
  [Submitting a Tool](#submitting-a-tool) below).

## Development Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
make install
make check
```

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m ruff format --check .
python -m mypy tests .github/scripts tools
python -m pytest
```

## Signing Off

Every commit is signed off by its author. Signing off certifies the
[Developer Certificate of Origin](https://developercertificate.org/): that
you wrote the change, or otherwise have the right to submit it under this
repository's license, and that it may be kept and redistributed with your
name on it.

Sign off as you commit, with `-s`, which adds a `Signed-off-by:` line with
the name and email git knows you by:

```bash
git commit -s -m "Say what the change does"
```

The email must be the commit's author's. A commit that missed it is
signed off by amending it, or every commit of a branch by rebasing it,
then pushing again:

```bash
git commit --amend -s --no-edit
git rebase --signoff main
git push --force-with-lease
```

CI's `sign-off` job checks each commit a pull request brings, and names
any that is not signed off by its author. A merge commit, and
Dependabot's, are not checked.

## Submitting a Tool

A tool is a folder, `tools/<name>/`, holding:

- `tool.json`, the definition `azathoth tool import` reads;
- `<name>.py`, its source, which runs in a process of its own: its inputs
  arrive as JSON on stdin, and its output leaves as JSON on stdout;
- `README.md`, saying what it does, what it needs to run, what each input
  and output means, and an example workflow step that calls it;
- `trust.json`, its tier and what it declares it touches, as
  [TRUST.md](TRUST.md) says.

A new tool from outside Eldritch starts as **community**. Review then
reads its code against its declaration: a tool that sends, writes,
deletes or spends must say so, and one that says less than it does is not
listed. Name its dependencies, and their licenses, in its `README.md`.

`tool.json` carries the tool's source in its `process` implementation.
Write the source in `<name>.py`, then copy it into the definition with
`make tools`, or on Windows with
`python .github/scripts/embed_tools.py`. The check refuses a definition
that does not carry exactly the source beside it, and a tool that would
run in Azathoth's own process.

Test a tool as Azathoth runs it: `tests/harness.py` runs its definition
with Azathoth's own executor, so it sees only what it grants itself.

## Before Opening a Pull Request

```bash
make tools
make check
python .github/scripts/check_sign_off.py main..HEAD
```

## License

What you contribute is licensed under this repository's MIT license.
