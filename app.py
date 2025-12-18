import cv2
import face_recognition
import os
import sqlite3
from datetime import datetime
from flask import Flask, render_template, Response, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "secure_attendance_key"

# ------------------ Load Known Faces ------------------
path = 'images'
known_encodings = []
known_names = []

for file in os.listdir(path):
    img = face_recognition.load_image_file(f"{path}/{file}")
    encodings = face_recognition.face_encodings(img)
    if encodings:
        known_encodings.append(encodings[0])
        known_names.append(os.path.splitext(file)[0])

# ------------------ Database ------------------
conn = sqlite3.connect('attendance.db', check_same_thread=False)
cursor = conn.cursor()

cursor.execute('''
CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    date TEXT,
    time TEXT
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE,
    password TEXT
)
''')
conn.commit()

cursor.execute("SELECT * FROM users WHERE username='admin'")
if cursor.fetchone() is None:
    hashed = generate_password_hash("admin123")
    cursor.execute("INSERT INTO users VALUES (NULL,?,?)", ("admin", hashed))
    conn.commit()

marked_names = []

# ------------------ Camera ------------------
camera = cv2.VideoCapture(0)

def generate_frames():
    while True:
        success, frame = camera.read()
        if not success:
            break

        small = cv2.resize(frame, (0,0), fx=0.25, fy=0.25)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)

        faces = face_recognition.face_locations(rgb)
        encodes = face_recognition.face_encodings(rgb, faces)

        for encode, loc in zip(encodes, faces):
            matches = face_recognition.compare_faces(known_encodings, encode)
            dist = face_recognition.face_distance(known_encodings, encode)

            if len(dist) > 0:
                idx = dist.argmin()
                if matches[idx]:
                    name = known_names[idx]

                    if name not in marked_names:
                        now = datetime.now()
                        cursor.execute(
                            "INSERT INTO attendance VALUES (NULL,?,?,?)",
                            (name, now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S"))
                        )
                        conn.commit()
                        marked_names.append(name)

                    y1,x2,y2,x1 = loc
                    y1,x2,y2,x1 = y1*4,x2*4,y2*4,x1*4
                    cv2.rectangle(frame,(x1,y1),(x2,y2),(0,255,0),2)
                    cv2.putText(frame,name,(x1,y1-10),
                                cv2.FONT_HERSHEY_SIMPLEX,1,(255,255,255),2)

        _, buffer = cv2.imencode('.jpg', frame)
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')

# ------------------ Login ------------------
@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        cursor.execute("SELECT password FROM users WHERE username=?", (username,))
        user = cursor.fetchone()

        if user and check_password_hash(user[0], password):
            session['user'] = username
            return redirect(url_for('index'))
        else:
            return render_template('login.html', error="Invalid login")

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('user', None)
    return redirect(url_for('login'))

# ------------------ Protected Pages ------------------
@app.route('/')
def index():
    if 'user' not in session:
        return redirect(url_for('login'))
    return render_template('index.html')

# ✅ UPDATED ATTENDANCE WITH DATE FILTER
@app.route('/attendance', methods=['GET','POST'])
def attendance():
    if 'user' not in session:
        return redirect(url_for('login'))

    from_date = request.form.get('from_date')
    to_date = request.form.get('to_date')

    if from_date and to_date:
        cursor.execute("""
        SELECT name,date,time FROM attendance
        WHERE date BETWEEN ? AND ?
        ORDER BY date DESC,time DESC
        """,(from_date,to_date))

    elif to_date and not from_date:
        cursor.execute("""
        SELECT name,date,time FROM attendance
        WHERE date=?
        ORDER BY time DESC
        """,(to_date,))

    elif from_date and not to_date:
        cursor.execute("""
        SELECT name,date,time FROM attendance
        WHERE date>=?
        ORDER BY date DESC
        """,(from_date,))

    else:
        cursor.execute("""
        SELECT name,date,time FROM attendance
        ORDER BY date DESC,time DESC
        """)

    records = cursor.fetchall()
    return render_template('attendance.html', records=records)

@app.route('/video_feed')
def video_feed():
    if 'user' not in session:
        return redirect(url_for('login'))

    return Response(generate_frames(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')

if __name__ == "__main__":
    app.run(debug=True)
