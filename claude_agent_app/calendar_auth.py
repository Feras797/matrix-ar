"""One-time script to authenticate with Google Calendar and generate token.json"""
import os
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/calendar"]

def main():
    if not os.path.exists("credentials.json"):
        print("Error: credentials.json not found in current directory")
        print("Please download it from Google Cloud Console and place it here.")
        return

    print("Opening browser for Google Calendar authentication...")
    flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
    creds = flow.run_local_server(port=0)

    with open("token.json", "w") as token:
        token.write(creds.to_json())

    print("Success! token.json created.")
    print("Calendar should now work with Jarvis.")

if __name__ == "__main__":
    main()
