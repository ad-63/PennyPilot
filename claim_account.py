import getpass, sys
from app import q, EMAIL, strong, generate_password_hash

u = q("SELECT id,name,password_hash FROM users WHERE id=1", one=True)
if not u: sys.exit("No user with id 1 found.")
if u["password_hash"] != "!": sys.exit("Account 1 is already claimed.")
name = input(f"Full name [{u['name']}]: ").strip() or u["name"]
email = input("Email: ").strip().lower()
pw = getpass.getpass("Password: ")
if not EMAIL.match(email): sys.exit("Invalid email.")
if not strong(pw): sys.exit("Password needs 8+ characters with letters and numbers.")
if getpass.getpass("Confirm password: ") != pw: sys.exit("Passwords do not match.")
if q("SELECT 1 FROM users WHERE email=%s AND id<>1", [email], one=True): sys.exit("Email already in use.")
q("UPDATE users SET name=%s,email=%s,password_hash=%s WHERE id=1 AND password_hash='!'", [name, email, generate_password_hash(pw)], write=True)
print("Done. Your existing records now belong to", email)
