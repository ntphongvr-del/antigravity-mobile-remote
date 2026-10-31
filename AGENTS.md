# Repository Rules & Constraints

## CRITICAL RELEASE & GIT PROTOCOL (MANDATORY)

For every task in this repository (`antigravity-mobile-remote`), the agent MUST strictly adhere to the following workflow:

1. **NEVER Git Push, Tag, Merge into Main, or Create GitHub Releases**:
   - **DO NOT** execute `git push` to origin under any circumstances.
   - **DO NOT** create or update git tags (e.g. `git tag ...`).
   - **DO NOT** merge feature branches into `main`.
   - **DO NOT** create GitHub Releases or publish release assets.
   - **ONLY PROCEED** with pushing, tagging, or merging when the user explicitly replies: `"push"`.

2. **Standard Completion Workflow**:
   - Implement changes and commit locally on a dedicated feature branch (e.g. `v1.3.0` or feature branch). Never commit experimental work directly to `main`.
   - Run all tests across the repository: `python -m unittest discover -s tests -p "test_*.py" -v`.
   - Save the full test run output to `test_results.txt`.
   - Package the repository into a release archive `.zip` (excluding `.git`, `data/`, `cloudflared.exe`, `__pycache__`, build folders).
   - Produce a git patch file against main via `git format-patch main --stdout > <version>.patch`.
   - Report the exact paths of the `.zip`, `.patch`, and `test_results.txt` to the user.
   - **STOP AND WAIT FOR USER REVIEW**. Only push after the user explicitly types `"push"`.
