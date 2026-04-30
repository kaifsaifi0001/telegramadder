import os
import json
import time
import random
import asyncio
from pymongo import MongoClient
from dotenv import load_dotenv
from telethon.sync import TelegramClient
import os
from dotenv import load_dotenv

# Load from parent directory for local testing
dotenv_path = os.path.join(os.path.dirname(__file__), '..', '.env')
load_dotenv(dotenv_path=dotenv_path)
from telethon.tl.functions.channels import InviteToChannelRequest
from telethon.errors.rpcerrorlist import (
    PeerFloodError,
    UserPrivacyRestrictedError,
    UserNotMutualContactError,
    UserChannelsTooMuchError,
    UserKickedError,
    UserBannedInChannelError
)
from colorama import init, Fore

init(autoreset=True)

def load_config():
    if not os.path.exists("config.json"):
        print(Fore.RED + "config.json not found!")
        return None
    with open("config.json", "r") as f:
        return json.load(f)

def get_db_collection():
    uri = os.environ.get("MONGODB_URI")
    db_name = os.environ.get("MONGODB_DB_NAME", "telegram_signal_bot")
    if not uri:
        print(Fore.RED + "Error: MONGODB_URI environment variable is missing!")
        return None
    client = MongoClient(uri)
    db = client[db_name]
    return db["adder_progress"]

def load_progress():
    collection = get_db_collection()
    if collection is None:
        return set()
    print(Fore.CYAN + "Loading progress from MongoDB...")
    docs = collection.find({}, {"username": 1})
    return set(doc["username"] for doc in docs if "username" in doc)

def save_progress(username):
    collection = get_db_collection()
    if collection is not None:
        collection.update_one({"username": username}, {"$set": {"username": username}}, upsert=True)

def load_data(filepath):
    if not os.path.exists(filepath):
        print(Fore.RED + f"Data file {filepath} not found!")
        return []
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    # Filter users with username
    valid_users = [u for u in data if u.get("username")]
    print(Fore.CYAN + f"Loaded {len(data)} users. Found {len(valid_users)} valid users with usernames.")
    return valid_users

async def init_clients(api_id, api_hash):
    clients = []
    # Find all session files in current directory
    session_files = [f for f in os.listdir() if f.endswith(".session")]
    
    if not session_files:
        print(Fore.RED + "No .session files found! Please run login.py first.")
        return clients

    for session_file in session_files:
        session_name = session_file.replace(".session", "")
        client = TelegramClient(session_name, api_id, api_hash)
        await client.connect()
        if not await client.is_user_authorized():
            print(Fore.RED + f"Session {session_file} is not authorized! Run login.py for it.")
            await client.disconnect()
            continue
            
        me = await client.get_me()
        print(Fore.GREEN + f"Loaded account: {me.first_name} (+{me.phone})")
        clients.append({
            "client": client,
            "phone": me.phone,
            "paused_until": 0
        })
        
    return clients

async def main():
    config = load_config()
    if not config: return
    
    # Try reading from config.json, otherwise fallback to Environment Variables (for Railway)
    api_id = config.get("api_id") or os.environ.get("API_ID")
    api_hash = config.get("api_hash") or os.environ.get("API_HASH")
    target_group = config.get("target_group") or os.environ.get("TARGET_GROUP")
    data_file = config.get("data_file", "data.json")
    delay_min = config.get("delay_min", 60)
    delay_max = config.get("delay_max", 120)
    pause_minutes = config.get("pause_on_flood_minutes", 1440)
    
    if not api_id or not api_hash or api_id == 1234567 or api_hash == "YOUR_API_HASH_HERE":
        print(Fore.RED + "Please provide actual api_id and api_hash in config.json or environment variables!")
        return
        
    users = load_data(data_file)
    if not users: return
    
    progress_set = load_progress()
    users_to_add = [u for u in users if u["username"] not in progress_set]
    print(Fore.CYAN + f"Filtered {len(users) - len(users_to_add)} already processed users.")
    print(Fore.CYAN + f"Remaining users to process: {len(users_to_add)}")
    users = users_to_add
    
    if not users:
        print(Fore.GREEN + "All users have been processed!")
        return
        
    clients = await init_clients(api_id, api_hash)
    if not clients: return
    
    print(Fore.YELLOW + f"Target Group: {target_group}")
    print(Fore.YELLOW + f"Total Active Accounts: {len(clients)}")
    print(Fore.CYAN + "Starting the adding process in 5 seconds...")
    await asyncio.sleep(5)
    
    added_count = 0
    failed_count = 0
    client_idx = 0
    
    for user in users:
        username = user["username"]
        
        # Find an active client
        active_client = None
        attempts = 0
        while attempts < len(clients):
            current = clients[client_idx]
            if time.time() > current["paused_until"]:
                active_client = current
                break
            # Move to next client
            client_idx = (client_idx + 1) % len(clients)
            attempts += 1
            
        if not active_client:
            print(Fore.RED + "ALL ACCOUNTS ARE CURRENTLY PAUSED DUE TO FLOOD ERRORS!")
            print(Fore.RED + "Stopping script.")
            break
            
        client = active_client["client"]
        phone = active_client["phone"]
        
        try:
            print(Fore.CYAN + f"[{phone}] Attempting to add @{username}...")
            
            # Resolve target group entity
            target_entity = await client.get_entity(target_group)
            
            # Resolve user entity
            user_to_add = await client.get_input_entity(username)
            
            # Add user
            await client(InviteToChannelRequest(
                channel=target_entity,
                users=[user_to_add]
            ))
            
            print(Fore.GREEN + f"[{phone}] SUCCESS: Added @{username}")
            save_progress(username)
            added_count += 1
            
        except PeerFloodError:
            print(Fore.RED + f"[{phone}] ERROR: PeerFloodError! Account is restricted from adding.")
            pause_time = time.time() + (pause_minutes * 60)
            active_client["paused_until"] = pause_time
            print(Fore.YELLOW + f"[{phone}] Pausing this account for {pause_minutes} minutes.")
            # We failed to add this user, so we should probably try with the next account immediately?
            # For safety, we'll just skip this user and let the loop continue with the next user and next account.
            failed_count += 1
            
        except UserPrivacyRestrictedError:
            print(Fore.YELLOW + f"[{phone}] SKIPPED: @{username}'s privacy settings prevent adding.")
            save_progress(username)
            failed_count += 1
            
        except UserNotMutualContactError:
            print(Fore.YELLOW + f"[{phone}] SKIPPED: Mutual contact required to add @{username}.")
            save_progress(username)
            failed_count += 1
            
        except UserChannelsTooMuchError:
            print(Fore.YELLOW + f"[{phone}] SKIPPED: @{username} is in too many channels/groups.")
            save_progress(username)
            failed_count += 1
            
        except (UserBannedInChannelError, UserKickedError):
            print(Fore.YELLOW + f"[{phone}] SKIPPED: @{username} is banned from the target group.")
            save_progress(username)
            failed_count += 1
            
        except Exception as e:
            err_msg = str(e)
            if "already a participant" in err_msg.lower() or "User is already a participant" in err_msg:
                print(Fore.GREEN + f"[{phone}] SKIPPED: @{username} is already in the group.")
                save_progress(username)
            elif "Cannot cast InputPeerChannel" in err_msg or "Cannot cast InputChannel" in err_msg:
                print(Fore.YELLOW + f"[{phone}] SKIPPED: @{username} is a channel or group, not a regular user.")
                save_progress(username)
            elif "Cannot cast InputPeerUser" in err_msg and "to any kind of InputChannel" in err_msg:
                print(Fore.RED + f"[{phone}] CONFIG ERROR: target_group '{target_group}' is invalid or resolving as a user.")
            else:
                print(Fore.RED + f"[{phone}] UNKNOWN ERROR while adding @{username}: {e}")
            failed_count += 1
            
        # Rotate to next client for the next user
        client_idx = (client_idx + 1) % len(clients)
        
        # Sleep random delay to prevent bans
        delay = random.randint(delay_min, delay_max)
        print(Fore.MAGENTA + f"Waiting {delay} seconds before next action...\n")
        await asyncio.sleep(delay)
        
    print(Fore.CYAN + "=== ADDING PROCESS COMPLETED ===")
    print(Fore.GREEN + f"Successfully added: {added_count}")
    print(Fore.YELLOW + f"Failed/Skipped: {failed_count}")
    
    # Disconnect all clients
    for c in clients:
        await c["client"].disconnect()

    print(Fore.CYAN + "Sleeping forever to prevent Railway container from restarting...")
    while True:
        await asyncio.sleep(3600)

if __name__ == "__main__":
    asyncio.run(main())
