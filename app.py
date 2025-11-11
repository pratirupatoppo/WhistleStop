import os
import json
import jwt
import datetime
import uuid
from functools import wraps
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from dotenv import load_dotenv
from twilio.rest import Client
from twilio.base.exceptions import TwilioException
import mysql.connector
from mysql.connector import Error, errorcode
from werkzeug.security import generate_password_hash, check_password_hash
from mysql.connector import Error, errorcode
from werkzeug.utils import secure_filename

# --- This must be at the very top ---
load_dotenv()
# -----------------------------------

app = Flask(__name__)
CORS(app)

# --- File Upload Configuration ---
UPLOAD_FOLDER = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
# ------------------------------------


# --- Auth Configuration ---
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'a-very-secret-fallback-key-replace-me')
app.config["JWT_SECRET_KEY"] = os.getenv('JWT_SECRET_KEY', 'another-secret-fallback-key-replace-me')
# ------------------------------


DB_CONFIG = {
    'host': 'Pratirupa.mysql.pythonanywhere-services.com',
    'user': 'Pratirupa',
    'password': 'Toppo@101204',
    'database': 'Pratirupa$project1_db'
}

# ---
# NEW TABLE REQUIRED FOR THIS FEATURE:
# ---
# CREATE TABLE live_shares (
#     id INT AUTO_INCREMENT PRIMARY KEY,
#     user_id INT NOT NULL,
#     share_token VARCHAR(36) NOT NULL UNIQUE,
#     latitude VARCHAR(50) NOT NULL,
#     longitude VARCHAR(50) NOT NULL,
#     expiry_time DATETIME NOT NULL,
#     last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
#     FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
# );
# ---


def get_db_connection():
    """Establishes a connection to the database."""
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        return conn
    except Error as e:
        print(f"Database connection error: {e}")
        return None

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# --- Twilio Client ---
TWILIO_ACCOUNT_SID = os.getenv('TWILIO_ACCOUNT_SID')
TWILIO_AUTH_TOKEN = os.getenv('TWILIO_AUTH_TOKEN')
TWILIO_PHONE_NUMBER = os.getenv('TWILIO_PHONE_NUMBER')
TWILIO_WHATSAPP_NUMBER = os.getenv('TWILIO_WHATSAPP_NUMBER')

twilio_client = None
if all([TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER, TWILIO_WHATSAPP_NUMBER]):
    twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    print("Twilio client initialized with SMS, Voice, and WhatsApp numbers.")
else:
    print("Warning: Missing one or more Twilio credentials in .env file.")


# --- Custom Token Decorator ---
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        if 'Authorization' in request.headers:
            auth_header = request.headers['Authorization']
            try:
                token = auth_header.split(" ")[1]
            except IndexError:
                return jsonify({"message": "Malformed token. Use 'Bearer <token>'."}), 401

        if not token:
            return jsonify({"message": "Token is missing!"}), 401

        try:
            data = jwt.decode(token, app.config['JWT_SECRET_KEY'], algorithms=["HS256"])
            current_user_id = data['identity']
        except jwt.ExpiredSignatureError:
            return jsonify({"message": "Token has expired!"}), 401
        except jwt.InvalidTokenError:
            return jsonify({"message": "Token is invalid!"}), 401

        return f(current_user_id, *args, **kwargs)
    return decorated
# -------------------------------------

# --- *** NEW: Route to serve the index.html (Homepage) *** ---
@app.route('/')
def serve_index():
    # This serves the index.html file as the homepage
    return send_from_directory(os.path.abspath(os.path.dirname(__file__)), 'index.html')
# -------------------------------------------------------------

# --- Route to serve the public tracking page ---
@app.route('/track')
def serve_tracking_page():
    # This serves the track.html file from your project's root directory
    return send_from_directory(os.path.abspath(os.path.dirname(__file__)), 'track.html')
# -----------------------------------------------------------


# --- User Registration Endpoint ---
@app.route('/register', methods=['POST'])
def register_user():
    data = request.get_json()
    name = data.get('name')
    phone = data.get('phone')
    password = data.get('password')

    if not name or not phone or not password:
        return jsonify({"message": "Name, phone, and password are required."}), 400

    hashed_password = generate_password_hash(password)

    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("INSERT INTO users (name, phone, password_hash) VALUES (%s, %s, %s)", (name, phone, hashed_password))
        conn.commit()
        return jsonify({"message": "User registered successfully!"}), 201
    except mysql.connector.IntegrityError:
        return jsonify({"message": "This phone number is already registered."}), 409
    except Error as e:
        return jsonify({"message": f"Database error: {e}"}), 500
    finally:
        cursor.close()
        conn.close()


# --- User Login Endpoint ---
@app.route('/login', methods=['POST'])
def login_user():
    data = request.get_json()
    phone = data.get('phone')
    password = data.get('password')

    if not phone or not password:
        return jsonify({"message": "Phone and password are required."}), 400

    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM users WHERE phone = %s", (phone,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()

    if user and check_password_hash(user['password_hash'], password):
        payload = {
            'identity': user['id'],
            'exp': datetime.datetime.utcnow() + datetime.timedelta(days=1)
        }
        access_token = jwt.encode(payload, app.config['JWT_SECRET_KEY'], algorithm="HS256")

        # Send the photo url (or None) to the frontend
        return jsonify(
            access_token=access_token,
            name=user['name'],
            profile_photo_url=user.get('profile_photo_url')
        ), 200
    else:
        return jsonify({"message": "Invalid phone number or password."}), 401


# --- Route to serve uploaded images ---
@app.route('/uploads/<path:filename>')
def serve_upload(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


# --- Route to upload a profile photo ---
@app.route('/upload_photo', methods=['POST'])
@token_required
def upload_photo(current_user_id):
    if 'profile_photo' not in request.files:
        return jsonify({"message": "No file part"}), 400

    file = request.files['profile_photo']
    if file.filename == '':
        return jsonify({"message": "No selected file"}), 400

    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        extension = filename.rsplit('.', 1)[1].lower()
        new_filename = f"user_{current_user_id}_profile.{extension}"

        save_path = os.path.join(app.config['UPLOAD_FOLDER'], new_filename)
        file.save(save_path)

        file_url = f"uploads/{new_filename}"

        conn = get_db_connection()
        if not conn:
            return jsonify({"message": "Database connection failed."}), 500

        cursor = conn.cursor()
        try:
            cursor.execute(
                "UPDATE users SET profile_photo_url = %s WHERE id = %s",
                (file_url, current_user_id)
            )
            conn.commit()
            return jsonify({
                "message": "Profile photo updated!",
                "profile_photo_url": file_url
            }), 200
        except Error as e:
            return jsonify({"message": f"Database error: {e}"}), 500
        finally:
            cursor.close()
            conn.close()

    else:
        return jsonify({"message": "File type not allowed."}), 400


# --- Route to REMOVE a profile photo ---
@app.route('/remove_photo', methods=['POST'])
@token_required
def remove_photo(current_user_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute("SELECT profile_photo_url FROM users WHERE id = %s", (current_user_id,))
        user = cursor.fetchone()

        if user and user.get('profile_photo_url'):
            filename = user['profile_photo_url'].split('/')[-1]
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            if os.path.exists(filepath):
                os.remove(filepath)
                print(f"Deleted file: {filepath}")

        cursor.execute(
            "UPDATE users SET profile_photo_url = NULL WHERE id = %s",
            (current_user_id,)
        )
        conn.commit()
        return jsonify({"message": "Profile photo removed."}), 200

    except Error as e:
        conn.rollback()
        return jsonify({"message": f"Database error: {e}"}), 500
    finally:
        cursor.close()
        conn.close()


# --- Get User Profile Endpoint ---
@app.route('/get_profile', methods=['GET'])
@token_required
def get_profile(current_user_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "SELECT id, name, phone, profile_photo_url, dob, gender FROM users WHERE id = %s",
        (current_user_id,)
    )
    user = cursor.fetchone()
    cursor.close()
    conn.close()

    if user:
        if user.get('dob'):
            user['dob'] = user['dob'].isoformat()
        return jsonify(user), 200
    else:
        return jsonify({"message": "User not found."}), 404


# --- Route to UPDATE profile details ---
@app.route('/update_profile', methods=['POST'])
@token_required
def update_profile(current_user_id):
    data = request.get_json()
    name = data.get('name')
    phone = data.get('phone')
    dob = data.get('dob') or None
    gender = data.get('gender') or None

    if not name or not phone:
        return jsonify({"message": "Name and phone are required."}), 400

    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE users SET name = %s, phone = %s, dob = %s, gender = %s WHERE id = %s",
            (name, phone, dob, gender, current_user_id)
        )
        conn.commit()
        return jsonify({"message": "Profile updated successfully!"}), 200
    except mysql.connector.IntegrityError:
        return jsonify({"message": "This phone number is already in use by another account."}), 409
    except Error as e:
        return jsonify({"message": f"Database error: {e}"}), 500
    finally:
        cursor.close()
        conn.close()


# --- /get_contacts ---
@app.route('/get_contacts', methods=['GET'])
@token_required
def get_contacts(current_user_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id, name, phone FROM trusted_contacts WHERE user_id = %s ORDER BY name ASC", (current_user_id,))
    contacts = cursor.fetchall()
    cursor.close()
    conn.close()
    return jsonify(contacts)


# --- /add_contact ---
@app.route('/add_contact', methods=['POST'])
@token_required
def add_contact(current_user_id):
    data = request.get_json()
    name = data.get('name')
    phone = data.get('phone')

    if not name or not phone:
        return jsonify({"message": "Name and phone are required."}), 400

    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("INSERT INTO trusted_contacts (name, phone, user_id) VALUES (%s, %s, %s)", (name, phone, current_user_id))
        conn.commit()
        new_contact_id = cursor.lastrowid
        cursor.execute("SELECT id, name, phone FROM trusted_contacts WHERE id = %s", (new_contact_id,))
        new_contact = cursor.fetchone()
        return jsonify({"message": "Contact added successfully!", "contact": new_contact}), 201
    except mysql.connector.IntegrityError:
        return jsonify({"message": "This contact phone number already exists."}), 409
    except Error as e:
        return jsonify({"message": f"Database error: {e}"}), 500
    finally:
        cursor.close()
        conn.close()


# --- /delete_contact ---
@app.route('/delete_contact', methods=['POST'])
@token_required
def delete_contact(current_user_id):
    data = request.get_json()
    phone_to_delete = data.get('phone')

    if not phone_to_delete:
        return jsonify({"message": "Phone number is required."}), 400

    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor()
    cursor.execute("DELETE FROM trusted_contacts WHERE phone = %s AND user_id = %s", (phone_to_delete, current_user_id))
    conn.commit()

    if cursor.rowcount > 0:
        message = "Contact deleted successfully."
        status_code = 200
    else:
        message = "Contact not found or does not belong to you."
        status_code = 404

    cursor.close()
    conn.close()
    return jsonify({"message": message}), status_code


# --- /sos ---
@app.route('/sos', methods=['POST'])
@token_required
def handle_sos(current_user_id):
    if not twilio_client:
        print("ERROR: Twilio client not initialized. Check .env variables.")
        return jsonify({"message": "Alert service not configured."}), 500

    location_data = request.get_json()
    latitude = location_data.get('latitude')
    longitude = location_data.get('longitude')

    if not latitude or not longitude:
        return jsonify({"message": "Location is required for SOS."}), 400

    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database error, cannot send alerts."}), 500

    cursor = conn.cursor(dictionary=True)

    try:
        # 1. Log the SOS event
        print(f"Logging SOS event for user {current_user_id}...")
        cursor.execute(
            "INSERT INTO sos_history (user_id, latitude, longitude) VALUES (%s, %s, %s)",
            (current_user_id, str(latitude), str(longitude))
        )
        conn.commit()
        print("SOS event logged successfully.")

        # 2. Get user's name and contacts
        cursor.execute("SELECT name, phone FROM trusted_contacts WHERE user_id = %s", (current_user_id,))
        contacts = cursor.fetchall()
        cursor.execute("SELECT name FROM users WHERE id = %s", (current_user_id,))
        user = cursor.fetchone()
        user_name = user['name'] if user else "A loved one"

        if not contacts:
            cursor.close()
            conn.close()
            return jsonify({"message": "No contacts configured. Please add contacts to your profile."}), 404

        # --- *** NEW LIVE SHARE LOGIC (THE FIX) *** ---
        # 3. Create a new live share session for this emergency
        new_token = str(uuid.uuid4())
        # Set a long expiry for an emergency, e.g., 3 hours (180 minutes)
        expiry = datetime.datetime.utcnow() + datetime.timedelta(minutes=180)

        cursor.execute(
            "INSERT INTO live_shares (user_id, share_token, latitude, longitude, expiry_time) VALUES (%s, %s, %s, %s, %s)",
            (current_user_id, new_token, str(latitude), str(longitude), expiry)
        )
        conn.commit()
        print(f"Created new LIVE SHARE token for SOS: {new_token}")

        # 4. Create the *correct* tracking link (use your PythonAnywhere URL)
        PUBLIC_BASE_URL = "https://Pratirupa.pythonanywhere.com"
        tracking_link = f"{PUBLIC_BASE_URL}/track?token={new_token}"
        # --- *** END OF FIX *** ---

        # 5. Send alerts using the new, correct link

        # This is the old, broken link we are replacing:
        # maps_link = f"http://googleusercontent.com/maps/google.com/1{latitude},{longitude}"

        sms_body = f"EMERGENCY ALERT from WhistleStop! {user_name} needs help! Live location: {tracking_link}"
        voice_body_text = f"Emergency alert from Whistle Stop! {user_name} needs help. Check your text messages for a live location link."
        twiml_instructions = f"<Response><Say>{voice_body_text}</Say></Response>"
        whatsapp_body = f"EMERGENCY ALERT from WhistleStop! {user_name} needs help! Live location: {tracking_link}"

        alerts_sent = 0
        alerts_failed = 0

        for contact in contacts:
            contact_phone = contact['phone']
            print(f"--- Alerting {contact['name']} at {contact_phone} ---")

            try:
                print(f"Sending SMS...")
                message_sms = twilio_client.messages.create(
                    body=sms_body,
                    from_=TWILIO_PHONE_NUMBER,
                    to=contact_phone
                )
                print(f"SMS sent: {message_sms.sid}")
                alerts_sent += 1
            except TwilioException as e:
                print(f"SMS failed for {contact_phone}: {e}")
                alerts_failed += 1

            try:
                print(f"Sending WhatsApp (Trial Mode)...")
                message_wa = twilio_client.messages.create(
                    from_=TWILIO_WHATSAPP_NUMBER,
                    to=f"whatsapp:{contact_phone}",
                    body=whatsapp_body
                )
                print(f"WhatsApp sent: {message_wa.sid}")
                alerts_sent += 1
            except TwilioException as e:
                print(f"WhatsApp failed for {contact_phone}: {e}")
                if "Permission to send" in str(e) or "not a valid 'To' number" in str(e):
                    print(f"ERROR: The number {contact_phone} has not joined the Twilio Sandbox.")
                alerts_failed += 1

            try:
                print(f"Making Voice Call...")
                call = twilio_client.calls.create(
                    twiml=twiml_instructions,
                    from_=TWILIO_PHONE_NUMBER,
                    to=contact_phone
                )
                print(f"Call initiated: {call.sid}")
                alerts_sent += 1
            except TwilioException as e:
                print(f"Voice Call failed for {contact_phone}: {e}")
                alerts_failed += 1

        print(f"--- Alerting complete. Sent: {alerts_sent}, Failed: {alerts_failed} ---")

    except Error as e:
        print(f"Database error during SOS: {e}")
        conn.rollback()
        return jsonify({"message": f"Database error: {e}"}), 500
    finally:
        cursor.close()
        conn.close()

    if alerts_sent > 0:
        return jsonify({"message": f"Alerts initiated to {len(contacts)} contact(s)."}), 200
    else:
        return jsonify({"message": "Failed to initiate any alerts."}), 500


# --- *** Helper function to send non-emergency notifications *** ---
def notify_contacts(user_id, message_body):
    if not twilio_client:
        print("Twilio client not configured. Skipping notification.")
        return

    conn = get_db_connection()
    if not conn:
        print("DB connection failed. Skipping notification.")
        return

    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT name, phone FROM trusted_contacts WHERE user_id = %s", (user_id,))
    contacts = cursor.fetchall()
    cursor.close()
    conn.close()

    if not contacts:
        print("No contacts to notify.")
        return

    print(f"Sending notification to {len(contacts)} contacts...")
    for contact in contacts:
        try:
            # Send SMS only for non-emergencies to save money/avoid spam
            twilio_client.messages.create(
                body=message_body,
                from_=TWILIO_PHONE_NUMBER,
                to=contact['phone']
            )
            print(f"Sent follow-up SMS to {contact['name']}")
        except TwilioException as e:
            print(f"Failed to send follow-up SMS to {contact['name']}: {e}")
# -------------------------------------------------------------------


# --- /start_follow Endpoint ---
@app.route('/start_follow', methods=['POST'])
@token_required
def start_follow(current_user_id):
    data = request.get_json()
    duration = data.get('duration') # e.g., 15
    if not duration:
        return jsonify({"message": "Duration is required."}), 400

    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT name FROM users WHERE id = %s", (current_user_id,))
    user = cursor.fetchone()
    user_name = user['name'] if user else "A loved one"
    cursor.close()
    conn.close()

    message = f"WhistleStop Info: {user_name} has started a {duration} minute safety timer. They will check in soon. You will be alerted if they don't."
    notify_contacts(current_user_id, message)

    return jsonify({"message": "Timer started and contacts notified."}), 200
# -----------------------------------------------


# --- /cancel_follow Endpoint ---
@app.route('/cancel_follow', methods=['POST'])
@token_required
def cancel_follow(current_user_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT name FROM users WHERE id = %s", (current_user_id,))
    user = cursor.fetchone()
    user_name = user['name'] if user else "A loved one"
    cursor.close()
    conn.close()

    message = f"WhistleStop Info: {user_name} has safely checked in and canceled their safety timer."
    notify_contacts(current_user_id, message)

    return jsonify({"message": "Timer cancelled and contacts notified."}), 200
# ------------------------------------------------


# --- /start_live_share Endpoint ---
@app.route('/start_live_share', methods=['POST'])
@token_required
def start_live_share(current_user_id):
    data = request.get_json()
    duration = data.get('duration') # e.g., 15 (minutes)
    latitude = data.get('latitude')
    longitude = data.get('longitude')

    if not all([duration, latitude, longitude]):
        return jsonify({"message": "Duration and location are required."}), 400

    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)

    try:
        # 1. Get user's name
        cursor.execute("SELECT name FROM users WHERE id = %s", (current_user_id,))
        user = cursor.fetchone()
        user_name = user['name'] if user else "A loved one"

        # 2. Create the unique share
        new_token = str(uuid.uuid4())
        expiry = datetime.datetime.utcnow() + datetime.timedelta(minutes=int(duration))

        cursor.execute(
            "INSERT INTO live_shares (user_id, share_token, latitude, longitude, expiry_time) VALUES (%s, %s, %s, %s, %s)",
            (current_user_id, new_token, str(latitude), str(longitude), expiry)
        )
        conn.commit()

        # 3. Notify contacts with the unique tracking link

        # *** THIS LINE IS NOW UPDATED WITH YOUR URL ***
        PUBLIC_BASE_URL = "https://Pratirupa.pythonanywhere.com"

        tracking_link = f"{PUBLIC_BASE_URL}/track?token={new_token}"

        message = f"WhistleStop Info: {user_name} is sharing their live location with you for {duration} minutes. Track them here: {tracking_link}"

        notify_contacts(current_user_id, message) # Uses your existing helper function

        return jsonify({"message": "Live share started!", "share_token": new_token}), 200

    except Error as e:
        conn.rollback()
        return jsonify({"message": f"Database error: {e}"}), 500
    finally:
        cursor.close()
        conn.close()

# --- /update_live_location Endpoint ---
@app.route('/update_live_location', methods=['POST'])
@token_required
def update_live_location(current_user_id):
    data = request.get_json()
    share_token = data.get('share_token')
    latitude = data.get('latitude')
    longitude = data.get('longitude')

    if not all([share_token, latitude, longitude]):
        return jsonify({"message": "Share token and location are required."}), 400

    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor()
    try:
        # Update the location, but also check expiry
        cursor.execute(
            "UPDATE live_shares SET latitude = %s, longitude = %s "
            "WHERE share_token = %s AND user_id = %s AND expiry_time > UTC_TIMESTAMP()",
            (str(latitude), str(longitude), share_token, current_user_id)
        )
        conn.commit()

        if cursor.rowcount == 0:
            return jsonify({"message": "Share not found or has expired."}), 404

        return jsonify({"message": "Location updated."}), 200
    except Error as e:
        conn.rollback()
        return jsonify({"message": f"Database error: {e}"}), 500
    finally:
        cursor.close()
        conn.close()

# --- *** NEW: /stop_live_share Endpoint *** ---
@app.route('/stop_live_share', methods=['POST'])
@token_required
def stop_live_share(current_user_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)
    try:
        # Get the user's name
        cursor.execute("SELECT name FROM users WHERE id = %s", (current_user_id,))
        user = cursor.fetchone()
        user_name = user['name'] if user else "A loved one"

        # Invalidate all active shares for this user.
        # This is simpler than passing the token back and forth.
        cursor.execute(
            "UPDATE live_shares SET expiry_time = UTC_TIMESTAMP() "
            "WHERE user_id = %s AND expiry_time > UTC_TIMESTAMP()",
            (current_user_id,)
        )
        conn.commit()

        # Notify contacts that the share has ended safely
        message = f"WhistleStop Info: {user_name} has stopped sharing their location."
        notify_contacts(current_user_id, message)

        return jsonify({"message": "Share stopped and contacts notified."}), 200

    except Error as e:
        conn.rollback()
        return jsonify({"message": f"Database error: {e}"}), 500
    finally:
        cursor.close()
        conn.close()
# ------------------------------------------------

# --- /get_live_location (PUBLIC) Endpoint ---
@app.route('/get_live_location/<share_token>', methods=['GET'])
def get_live_location(share_token):
    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT u.name, ls.latitude, ls.longitude, ls.last_updated "
            "FROM live_shares ls JOIN users u ON ls.user_id = u.id "
            "WHERE ls.share_token = %s AND ls.expiry_time > UTC_TIMESTAMP()",
            (share_token,)
        )
        location_data = cursor.fetchone()

        if not location_data:
            return jsonify({"message": "This share is no longer active or is invalid."}), 404

        # Format for JSON
        location_data['last_updated'] = location_data['last_updated'].isoformat()
        return jsonify(location_data), 200

    except Error as e:
        return jsonify({"message": f"Database error: {e}"}), 500
    finally:
        cursor.close()
        conn.close()


# --- /delete_account ---
@app.route('/delete_account', methods=['POST'])
@token_required
def delete_account(current_user_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor()

    try:
        conn.start_transaction()

        cursor.execute("SELECT profile_photo_url FROM users WHERE id = %s", (current_user_id,))
        user = cursor.fetchone()
        if user and user[0]:
            filename = user[0].split('/')[-1]
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            if os.path.exists(filepath):
                os.remove(filepath)
                print(f"Deleted file for user {current_user_id}: {filepath}")

        print(f"Attempting to delete all data for user_id: {current_user_id}")

        cursor.execute("DELETE FROM sos_history WHERE user_id = %s", (current_user_id,))
        print(f"Deleted {cursor.rowcount} rows from sos_history.")

        cursor.execute("DELETE FROM trusted_contacts WHERE user_id = %s", (current_user_id,))
        print(f"Deleted {cursor.rowcount} rows from trusted_contacts.")

        # --- NEW: Delete live shares as well ---
        cursor.execute("DELETE FROM live_shares WHERE user_id = %s", (current_user_id,))
        print(f"Deleted {cursor.rowcount} rows from live_shares.")
        # --- END NEW ---

        cursor.execute("DELETE FROM users WHERE id = %s", (current_user_id,))
        print(f"Deleted {cursor.rowcount} rows from users.")

        conn.commit()

        return jsonify({"message": "Account successfully deleted."}), 200

    except Error as e:
        conn.rollback()
        print(f"Database error during account deletion: {e}")
        return jsonify({"message": f"Database error: {e}"}), 500
    finally:
        cursor.close()
        conn.close()


# --- /get_history ---
@app.route('/get_history', methods=['GET'])
@token_required
def get_history(current_user_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"message": "Database connection failed."}), 500

    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT latitude, longitude, trigger_time FROM sos_history "
            "WHERE user_id = %s ORDER BY trigger_time DESC",
            (current_user_id,)
        )
        history = cursor.fetchall()

        for item in history:
            item['trigger_time'] = item['trigger_time'].isoformat()

        cursor.close()
        conn.close()
        return jsonify(history), 200

    except Error as e:
        cursor.close()
        conn.close()
        return jsonify({"message": f"Database error: {e}"}), 500


if __name__ == '__main__':
    if not os.path.exists(UPLOAD_FOLDER):
        os.makedirs(UPLOAD_FOLDER)
    app.run(host='0.0.0.0', port=5000, debug=True)