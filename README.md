# TalentIntel

TalentIntel is a resume parser and review workspace for recruiters and job seekers. A recruiter can compare applicants against the same role and open the sentence behind each matched requirement. A job seeker can see which requirements their resume mentions, revise the wording, and download the edited draft.

## The problem

A job description lists requirements in one place, while the evidence for them can be scattered across work history, projects, and skills sections. A reviewer comparing several resumes has to find those passages again for each applicant. Simple keyword searches can also mislead: a search for Java can match JavaScript. On the candidate side, a suggested rewrite can introduce an achievement the person never claimed.

## How TalentIntel solves it

1. **Read the document.** The FastAPI backend extracts text from PDF, DOCX, and TXT files. It uses pypdf for PDFs and python-docx for Word documents. Optional Groq integration helps structure resume and job-description fields. A local parser supports reviews without a provider key.
2. **Connect requirements to evidence.** The matching code checks for complete technical terms, including names such as C++ and C#. For each match, it returns a passage from the extracted resume. The React interface lets a recruiter inspect that passage or compare two candidates against the same requirement.
3. **Keep the candidate in control of edits.** The candidate view places a suggested change beside the original wording. The candidate can edit, accept, or dismiss it and download the resulting text. Local wording rules preserve the original claim.
4. **Save the review.** FastAPI uses SQLAlchemy to link the candidate, target job, and evaluation in PostgreSQL on Neon. Authorized administrators can retrieve the saved result. SQLite is available for local development.

## What the project produces

In a verified test, the role required **SQL** and **Python**. The fictional candidate’s resume contained the sentence **“Maintained SQL reports.”** The local API processed the file against the live Neon database.

| Output | Verified result |
| --- | --- |
| Required terms found | SQL, one of the two required terms |
| Supporting passage | “Maintained SQL reports.” |
| Required terms without a mention | Python |
| Saved evaluation | Administrator history returned the same score and verdict as the evaluation response. The database linked that evaluation to the correct candidate and job. |

A recruiter can use this result to ask about Python experience. The missing mention alone cannot establish whether the candidate knows Python. The test records were rolled back after verification.

Other outputs include a **CSV of the recruiter’s displayed results**, a **plain-text resume draft** for the candidate, and **per-file outcomes** for batch uploads. In a mixed-batch test, a readable document produced an evaluation and an empty file returned its own failure reason, even when both files had the same name.

## Run locally on Windows

Use Python 3.11 and Node 22.12 or newer. Start the backend from the project root in PowerShell.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

Start the frontend in a second terminal from the project root.

```powershell
cd frontend
npm ci
npm run dev
```

Open the local address printed by Vite. The backend exposes interactive API documentation at `http://localhost:8000/docs`.

## Review a resume

- In **Hiring review**, choose a sample role or paste a job description. For offline custom roles, use a line such as `Required skills: SQL, Python` to specify terms.
- Upload PDF, DOCX or TXT documents, or select the four fictional samples. Each uploaded file has a 15 MB limit. Image-only scans need text extraction before upload.
- Select **Review resumes**. Results show exact required terms located in the extracted text. Open **View evidence** to see the corresponding passage. Select two people to compare their evidence. CSV export follows the displayed ordering.
- In **My resume**, select a document and choose **Review against role**. Reviewers can edit the extracted draft, accept or dismiss suggested wording, and download a plain-text copy. Draft changes last while that review is open.
- Term coverage measures wording in the document. It cannot establish proficiency, predict an employer’s screening decision, or inspect visual layout. A human reviewer should check the evidence and the original document.

## Provider and history settings

The app works without a Groq key. With a valid key, Groq can process document text for structured extraction and rubric evaluation. The review interface displays term coverage and original passages. Wording suggestions and the streamed summary use deterministic local rules. If both model requests fail, extraction falls back to the local parser.

The backend reads `GROQ_API_KEY` from its environment or local `.env`. A personal key in **API settings** overrides the server key for the browser tab. Only supply a key if you intend to send the document to Groq.

Batch evaluation writes candidate information to the configured database. Public history reads are disabled. An administrator can optionally set `HISTORY_ADMIN_KEY` on the backend and send it in the `X-History-Key` header to read instance-wide history. Keep this secret off the frontend. This is an administrator endpoint for a single instance. Separate customer workspaces require tenant-specific authentication and storage policies.

## Deployment

Build the frontend from `frontend` with `npm ci` and `npm run build`; publish `dist`. Set `VITE_API_BASE_URL` to the backend HTTPS URL ending in `/api/v1` **before** building. Use the Render Blueprint start command, which runs the database migration before starting FastAPI. Set DATABASE_URL to your Neon pooled PostgreSQL URL for persistent storage. For local development, set it in the root .env and restart the backend, or leave it empty for SQLite. Switching connections does not copy existing SQLite records. The repository includes Vercel, Render and Docker configuration. Public sample documents live in `backend/app/utils/samples`.

## Verification

Frontend checks are `npm run lint` and `npm run build`. Backend scripts in `backend/tests` cover extraction, scoring, API routes, evidence, duplicate filenames, partial failures, missing information and history access. Use a disposable database for tests. To force offline mode, set an empty provider key in the Python test process before importing the app, so local dotenv configuration cannot select a live model.

## GitHub and hosting setup

1. Publish a clean snapshot of the working tree to a new Git repository. The original commit history contains personal resumes. Keep the original repository private until its history has been reviewed. The public demo and CI use fictional documents.
2. Import the repository into Vercel using the Vite preset and the frontend root directory. Copy the production origin, including HTTPS.
3. Create a Render Blueprint from the repository. Set CORS_ORIGINS to a JSON array containing the exact frontend origin, for example `["https://your-project.vercel.app"]`. List any custom domains individually. In Neon, open Connect, select the intended branch, role and database, and enable connection pooling. Copy the full URL, including TLS parameters, into the Render DATABASE_URL secret. The Blueprint creates only the backend service.
4. In Vercel, set VITE_API_BASE_URL to the Render service URL followed by /api/v1, then redeploy. Open the backend /health endpoint and confirm database_connected is true. Run a fictional sample from the hosted frontend.
5. Require the frontend and backend GitHub Actions checks on the default branch. Keep Groq and database credentials in Render secrets. Choose the database retention, backup policy and service plan appropriate for your deployment before collecting real applicant data.

## Production release

This deployment serves one trusted hiring workspace. Render generates REVIEW_ACCESS_KEY. Give it only to authorized reviewers, who enter it in API settings. Use a separate HISTORY_ADMIN_KEY for administrators. Rotate workspace access when a reviewer leaves. Use separate deployments and databases for separate organizations.

The Render start command runs the initial PostgreSQL migration under a transaction lock before starting FastAPI. An existing unversioned schema requires review before baselining. Back up Neon before future schema changes. The readiness probe checks the application tables and migration version. CI runs the backend integration suite against PostgreSQL.

Uploads can contain personal information. Tell applicants the purpose, recipients (including Groq when enabled), and retention period before collection. The database retains records until an administrator deletes them. Schedule the retention command according to your policy. From the backend directory run `python -m app.db.privacy --older-than-days 30` to preview and append `--apply` to delete. For an individual request use `--candidate-id ID` from administrator history. Candidate deletion cascades to evaluations. Manage backup retention separately in Neon.

After release, check /health, enter the workspace key, review a fictional sample through Vercel, and confirm its saved evaluation via administrator history. Only enable real applicant uploads after this hosted smoke check.
