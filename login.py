import os
import json
from telethon.sync import TelegramClient
from colorama import init, Fore

init(autoreset=True)

def load_config():
    if not os.path.exists("config.json"):
        print(Fore.RED + "Error: config.json not found!")
        return None
    with open("config.json", "r") as f:
        return json.load(f)

def main():
    config = load_config()
    if not config:
        return
        
    api_id = config.get("api_id")
    api_hash = config.get("api_hash")
    
    if api_id == 1234567 or not api_hash or api_hash == "YOUR_API_HASH_HERE":
        print(Fore.RED + "Please update config.json with your actual api_id and api_hash!")
        return

    print(Fore.CYAN + "=== Telegram Multi-Account Login ===")
    print("Enter the phone number for the account you want to log in to.")
    print("Format: Country code + Number (e.g., +919876543210)")
    
    phone = input(Fore.YELLOW + "Phone Number: ").strip()
    if not phone:
        print(Fore.RED + "Phone number cannot be empty.")
        return
        
    # The session file will be named after the phone number
    session_name = f"session_{phone.replace('+', '')}"
    
    print(Fore.CYAN + f"Initializing session: {session_name}.session")
    
    client = TelegramClient(session_name, api_id, api_hash)
    
    async def login():
        await client.connect()
        if not await client.is_user_authorized():
            print(Fore.YELLOW + f"Sending OTP to {phone}...")
            await client.send_code_request(phone)
            
            code = input(Fore.YELLOW + "Enter the login code: ").strip()
            try:
                await client.sign_in(phone, code)
            except Exception as e:
                # Handle 2FA password if required
                if "SessionPasswordNeededError" in str(e) or "password" in str(e).lower():
                    password = input(Fore.YELLOW + "Account has 2FA. Enter your password: ").strip()
                    await client.sign_in(password=password)
                else:
                    print(Fore.RED + f"Login failed: {e}")
                    return
        
        me = await client.get_me()
        print(Fore.GREEN + f"Successfully logged in as: {me.first_name} (@{me.username}) - {me.phone}")
        print(Fore.GREEN + f"Session saved as {session_name}.session")
        
    with client:
        client.loop.run_until_complete(login())

if __name__ == "__main__":
    main()
