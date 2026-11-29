# Сурах Бичиг AI frontend

This React/Vite app uses the browser-facing API. It does not contain or request
provider credentials.

```sh
cd frontend
npm install
npm run dev
```

The Vite development server proxies `/api` to `http://127.0.0.1:8000`. Start the
FastAPI service separately as described in the repository's `API.md`. For a
deployed or separately hosted API, set `VITE_API_BASE_URL` to its origin when
building or running Vite, for example:

```sh
VITE_API_BASE_URL=https://api.example.org npm run build
```

`frontend/.env.example` is a committed template for the API origin; copy it to
a local `.env.local` and replace the example origin. Only public frontend
configuration belongs in `VITE_*` variables. Never put provider credentials in
the browser bundle.

Run the production build and focused frontend tests with `npm run build` and
`npm test`.

For browser interaction checks without contacting the real API, run these in
separate terminals:

```sh
MOCK_API_PORT=8001 npm run mock-api
MOCK_API_PORT=8001 npm run dev
```

The mock catalog mirrors the 12 represented books in grades 10–11. Its sample
answer and excerpts are synthetic and are only for checking interface states;
they are not textbook content and must not be used for a demo answer. Fixtures
include `mock:not-found`, `mock:retry`, `mock:slow`, `mock:math`,
`mock:unsafe`, and `mock:unknown-page`. The mock listens on loopback only and
does not read or write textbook data. Using port 8001 keeps it separate from
the real API's default port 8000.
