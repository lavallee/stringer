# Third-party notices

Stringer's own code is MIT licensed (`LICENSE`). This lists what else is in the repository, and what
the build puts into `web/index.html`.

## In this repository

| Item | Where | Licence |
|---|---|---|
| [shadcn/ui](https://github.com/shadcn-ui/ui) components, © 2023 shadcn, some changed | `ui/src/components/ui/`, `ui/src/hooks/` | MIT |
| [wheelhouse](https://github.com/lavallee/wheelhouse) template parts, © 2026 Marc Lavallee | `ui/src/components/`, `ui/src/lib/` | MIT |
| [toucan](https://github.com/lavallee/toucan) agent client and transcript adapter, © 2026 Marc Lavallee, adapted | `backend/stringer/agent/`, `ui/src/logic/codex-messages.ts` | MIT |

No fonts or datasets are kept here, and the one image is a screenshot of the sample notebook. The notebooks, documents and figures under
`backend/tests/` and in the sample notebook are invented.

## Added by the build

`npm run build` writes one file, `web/index.html`, with these inside it. If you publish that file or
an image containing it, keep their notices with it.

| Item | Licence |
|---|---|
| [Geist](https://github.com/vercel/geist-font) variable font, © 2024 The Geist Project Authors | SIL Open Font License 1.1 (`node_modules/@fontsource-variable/geist/LICENSE`) |
| [React](https://react.dev), [Radix UI](https://www.radix-ui.com), [Tailwind CSS](https://tailwindcss.com), cn, tw-animate-css, clsx, tailwind-merge, mdast and micromark | MIT |
| [Lucide](https://lucide.dev) icons | ISC, with parts from Feather under MIT |
| [jsdiff](https://github.com/kpdecker/jsdiff) | BSD 3-Clause |
| [class-variance-authority](https://github.com/joe-bell/cva) | Apache 2.0 |

Python dependencies are installed by uv, not copied here: Starlette, uvicorn and httpx
(BSD 3-Clause), watchfiles and wheelhouse (MIT), and what they need.

## The MIT licence, as it applies to shadcn/ui

Copyright (c) 2023 shadcn

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense,
and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial
portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT
LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION
WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
