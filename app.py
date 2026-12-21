import os
import random
from datetime import datetime, timezone
from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user

app = Flask(__name__)

app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'replace-with-a-strong-secret-key')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get(
    'DATABASE_URL',
    'mysql+pymysql://ckg:YOUR_PASSWORD@mysql-ckg2026-ckg-6be6.d.aivencloud.com:24737/defaultdb'
)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Optional: set DB_SSL_CA to the path of your Aiven CA certificate if required
engine_options = {
    'pool_pre_ping': True,
    'pool_recycle': 280,
}
ssl_ca_path = os.environ.get('DB_SSL_CA')
if ssl_ca_path:
    engine_options['connect_args'] = {'ssl': {'ca': ssl_ca_path}}
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = engine_options

db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = 'login'

ALLOWED_LANGS = ('ja', 'en', 'bilingual')


class Question(db.Model):
    __tablename__ = 'kiran_question'
    id = db.Column(db.Integer, primary_key=True)
    question_en = db.Column(db.Text, nullable=False)
    question_ja = db.Column(db.Text, nullable=False)
    option_a_en = db.Column(db.Text, nullable=False)
    option_a_ja = db.Column(db.Text, nullable=False)
    option_b_en = db.Column(db.Text, nullable=False)
    option_b_ja = db.Column(db.Text, nullable=False)
    option_c_en = db.Column(db.Text, nullable=False)
    option_c_ja = db.Column(db.Text, nullable=False)
    option_d_en = db.Column(db.Text, nullable=False)
    option_d_ja = db.Column(db.Text, nullable=False)
    correct_answer = db.Column(db.String(1), nullable=False)  # Stores 'A', 'B', 'C', or 'D'


class User(UserMixin, db.Model):
    __tablename__ = 'kiran_user'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    last_seen = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))  # Activity tracking
    scores = db.relationship('ScoreHistory', backref='user', lazy=True)


class ScoreHistory(db.Model):
    __tablename__ = 'kiran_score_history'
    id = db.Column(db.Integer, primary_key=True)
    score = db.Column(db.Integer, nullable=False)
    total = db.Column(db.Integer, nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    user_id = db.Column(db.Integer, db.ForeignKey('kiran_user.id'), nullable=False)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# Automatically update user's last active timestamp on requests
@app.before_request
def update_last_seen():
    if current_user.is_authenticated:
        current_user.last_seen = datetime.now(timezone.utc)
        db.session.commit()


with app.app_context():
    db.create_all()
    if Question.query.count() == 0:
        sample_q = Question(
            question_en="What does CPU stand for?",
            question_ja="CPUの略称は何ですか？",
            option_a_en="Central Processing Unit",
            option_a_ja="中央演算処理装置",
            option_b_en="Computer Personal Unit",
            option_b_ja="パーソナルコンピュータ装置",
            option_c_en="Central Program Utility",
            option_c_ja="中央プログラムユーティリティ",
            option_d_en="Control Processing Unit",
            option_d_ja="制御処理装置",
            correct_answer="A"
        )
        db.session.add(sample_q)
        db.session.commit()


# Root URL '/' is the Login page (Landing Page)
@app.route('/', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('select_questions'))

    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if user and check_password_hash(user.password_hash, request.form['password']):
            login_user(user)
            return redirect(url_for('select_questions'))
        flash('Invalid username or password.')
    return render_template('login.html')


# Step 1: select how many questions to attend
@app.route('/select-questions', methods=['GET'])
@login_required
def select_questions():
    total_available = Question.query.count()
    return render_template('select_questions.html', total_available=total_available)


# Step 2: select display language between select_questions and quiz
@app.route('/select-language', methods=['GET'])
@login_required
def select_language():
    total_available = Question.query.count()
    if total_available == 0:
        flash('No questions available yet.')
        return redirect(url_for('select_questions'))

    num_requested = request.args.get('num', default=total_available, type=int)
    num_to_pick = max(1, min(num_requested, total_available))
    return render_template('select_language.html', num=num_to_pick, total_available=total_available)


# Step 3: Quiz page
@app.route('/quiz', methods=['GET', 'POST'])
@login_required
def quiz():
    all_questions = Question.query.all()
    total_available = len(all_questions)

    if total_available == 0:
        flash('No questions available yet.')
        return redirect(url_for('select_questions'))

    if request.method == 'POST':
        lang = request.form.get('lang', 'ja')
        if lang not in ALLOWED_LANGS:
            lang = 'ja'

        question_ids = [int(qid) for qid in request.form.getlist('question_ids') if qid.isdigit()]
        selected_questions = Question.query.filter(Question.id.in_(question_ids)).all()

        score = 0
        quiz_data = []
        for q in selected_questions:
            selected_ans = request.form.get(f'question_{q.id}')
            if selected_ans == q.correct_answer:
                score += 1

            options = [
                {'label': 'A', 'en': q.option_a_en, 'ja': q.option_a_ja},
                {'label': 'B', 'en': q.option_b_en, 'ja': q.option_b_ja},
                {'label': 'C', 'en': q.option_c_en, 'ja': q.option_c_ja},
                {'label': 'D', 'en': q.option_d_en, 'ja': q.option_d_ja},
            ]
            quiz_data.append({
                'id': q.id,
                'question_en': q.question_en,
                'question_ja': q.question_ja,
                'options': options,
                'correct_answer': q.correct_answer
            })

        total_attended = len(selected_questions)
        if current_user.is_authenticated and total_attended > 0:
            new_score = ScoreHistory(
                score=score,
                total=total_attended,
                user_id=current_user.id
            )
            db.session.add(new_score)
            db.session.commit()

        return render_template('quiz.html', quiz_data=quiz_data, score=score, total=total_attended, lang=lang)

    lang = request.args.get('lang', 'ja')
    if lang not in ALLOWED_LANGS:
        lang = 'ja'

    num_requested = request.args.get('num', default=total_available, type=int)
    num_to_pick = max(1, min(num_requested, total_available))
    chosen_questions = random.sample(all_questions, num_to_pick)

    quiz_data = []
    for q in chosen_questions:
        options = [
            {'label': 'A', 'en': q.option_a_en, 'ja': q.option_a_ja},
            {'label': 'B', 'en': q.option_b_en, 'ja': q.option_b_ja},
            {'label': 'C', 'en': q.option_c_en, 'ja': q.option_c_ja},
            {'label': 'D', 'en': q.option_d_en, 'ja': q.option_d_ja},
        ]
        random.shuffle(options)

        quiz_data.append({
            'id': q.id,
            'question_en': q.question_en,
            'question_ja': q.question_ja,
            'options': options,
            'correct_answer': q.correct_answer
        })

    return render_template('quiz.html', quiz_data=quiz_data, score=None, total=len(quiz_data), lang=lang)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('select_questions'))

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        if User.query.filter_by(username=username).first():
            flash('Username already exists. Please choose another.')
            return redirect(url_for('register'))

        is_first_user = (User.query.count() == 0)
        new_user = User(
            username=username,
            password_hash=generate_password_hash(password),
            is_admin=is_first_user
        )
        db.session.add(new_user)
        db.session.commit()
        login_user(new_user)
        return redirect(url_for('select_questions'))

    return render_template('register.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


@app.route('/dashboard')
@login_required
def dashboard():
    user_scores = ScoreHistory.query.filter_by(user_id=current_user.id).order_by(ScoreHistory.timestamp.desc()).all()
    return render_template('dashboard.html', scores=user_scores)


@app.route('/admin', methods=['GET', 'POST'])
@login_required
def admin():
    if not current_user.is_admin:
        return "Access Denied: Admins only.", 403

    if request.method == 'POST':
        new_question = Question(
            question_en=request.form['question_en'],
            question_ja=request.form['question_ja'],
            option_a_en=request.form['option_a_en'],
            option_a_ja=request.form['option_a_ja'],
            option_b_en=request.form['option_b_en'],
            option_b_ja=request.form['option_b_ja'],
            option_c_en=request.form['option_c_en'],
            option_c_ja=request.form['option_c_ja'],
            option_d_en=request.form['option_d_en'],
            option_d_ja=request.form['option_d_ja'],
            correct_answer=request.form['correct_answer']
        )
        db.session.add(new_question)
        db.session.commit()
        return redirect(url_for('admin'))

    # Gather data analytics metrics
    total_users = User.query.count()
    total_questions = Question.query.count()
    all_scores = ScoreHistory.query.all()
    total_attempts = len(all_scores)
    avg_score = round(sum(s.score for s in all_scores) / total_attempts, 2) if total_attempts > 0 else 0
    users_data = User.query.all()
    all_questions_list = Question.query.order_by(Question.id.desc()).all()

    return render_template(
        'admin.html',
        questions=all_questions_list,
        total_users=total_users,
        total_questions=total_questions,
        total_attempts=total_attempts,
        avg_score=avg_score,
        users_data=users_data
    )


@app.route('/admin/delete/<int:question_id>', methods=['POST'])
@login_required
def delete_question(question_id):
    if not current_user.is_admin:
        return "Access Denied: Admins only.", 403

    question_to_delete = db.session.get(Question, question_id)
    if not question_to_delete:
        abort(404)
    db.session.delete(question_to_delete)
    db.session.commit()

    return redirect(url_for('admin'))


if __name__ == '__main__':
    app.run(debug=True)