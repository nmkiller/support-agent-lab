# FastAPI Backend Deployment

This project can run as a public FastAPI demo service on Render, Railway, or any Docker-compatible host.

For interview demos, use the safe defaults:

- `MODEL_BACKEND=fake`
- `DEMO_MODE=true`
- `DATABASE_URL=sqlite+pysqlite:////tmp/support_agent.db`

These settings do not call OpenAI, do not consume tokens, and do not require an API key.

## Render

1. Push this repository to GitHub.
2. Create a new Render Web Service from the repository.
3. Choose Docker as the runtime.
4. Keep the environment variables from `render.yaml`.
5. After deployment, open:

```text
https://your-render-service.onrender.com/demo
```

## Production Notes

For a real deployment, replace SQLite with SQL Server or another managed database, keep API keys in the cloud platform's secret manager, and never commit `.env`.