# GitHub Pages Experience Link

This folder contains a pure static demo page for the multi-agent support workflow.

It is safe to publish because it:

- does not include API keys;
- does not call OpenAI;
- does not connect to a real database;
- uses simulated data to demonstrate the workflow.

## How to publish

1. Push this repository to GitHub.
2. Open the repository on GitHub.
3. Go to `Settings` -> `Pages`.
4. Set `Source` to `Deploy from a branch`.
5. Select your default branch, usually `master` or `main`.
6. Select the `/docs` folder.
7. Click `Save`.

After GitHub finishes deployment, the experience link will look like:

```text
https://YOUR_GITHUB_USERNAME.github.io/YOUR_REPOSITORY_NAME/
```

## What this page demonstrates

- normal multi-agent collaboration;
- human approval for high-risk refund actions;
- timeout retry and idempotency protection.

The real FastAPI backend remains in `src/support_agent/` and can be deployed separately with the root `Dockerfile` or `render.yaml`.