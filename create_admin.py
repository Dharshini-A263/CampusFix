from getpass import getpass
from werkzeug.security import generate_password_hash
from database import get_db, init_db

def main():
    init_db()
    print("Create the initial CampusFix administrator.")
    name = input("Full name: ").strip()
    username = input("Username: ").strip()
    password = getpass("Password (at least 12 characters recommended): ")
    confirm = getpass("Confirm password: ")
    if not name or len(username) < 3 or len(password) < 8 or password != confirm:
        print("Invalid details, password too short, or passwords do not match.")
        return
    try:
        with get_db() as db:
            db.execute(
                "INSERT INTO users(full_name,username,password_hash,role) VALUES (?,?,?,?)",
                (name, username, generate_password_hash(password), "admin")
            )
        print("Admin account created. Start the app with: python app.py")
    except Exception as exc:
        print("Could not create account. Username may already exist.", exc)

if __name__ == "__main__":
    main()
