# Interactive demo

Run the existing backend and frontend using the README instructions, then open `/demo` on the frontend. Apply migrations with `alembic upgrade head` from `backend` first.

Start a workspace, explore the guided tour, and switch between Maya and Arjun to review a synthetic document, request limited emergency access, and approve or revoke it. The QR opens the demo access flow. The separate continuity flow requires evidence and manual review. Reset replaces only the current synthetic workspace; exit removes it.

The documents, identities, medical scenarios and extraction preview are synthetic. No bank connection, medical verification, legal determination or money movement occurs. The extraction correction is a scripted demonstration, while permission decisions use the backend authorization rules. Continuity guidance does not establish inheritance rights or replace institutional procedures.

Use a reachable frontend URL for QR scans on another device. Deploy behind HTTPS with the existing secure-cookie configuration. Demo workspaces expire after two hours; schedule removal of expired demo data and encrypted files before public deployment. Restrict public demo creation and monitor storage usage.
