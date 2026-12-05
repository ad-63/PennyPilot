# PennyPilot v1.4.0 (upgrade of an existing database)

Never run schema.sql on a database that already has data. Migrations never drop or change your records.

1. Backup first: `mysqldump -u root -p pennypilot > pennypilot_backup.sql`
2. Check ownership: `SELECT user_id, COUNT(*) FROM expenses GROUP BY user_id;` (should be only 1)
3. Apply in order (each is safe to run twice):
   - `mysql -u root -p < migrations/001_accounts.sql`
   - `mysql -u root -p < migrations/002_features.sql`
4. `pip install -r requirements.txt`
5. First time only: `python claim_account.py` (puts your name, email and password on existing user 1)
6. `python app.py`, open http://127.0.0.1:5000, sign in
7. Optional later: `migrations/003_drop_budgets_OPTIONAL.sql`

VS Code: open the folder, run `python app.py` in the terminal. Set `DB_USER` and `DB_PASS` first if your MySQL login is not root with an empty password.
