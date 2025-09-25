from flask import Flask, session, render_template, redirect, url_for, request, flash, abort, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename  # For secure file names
import os

app = Flask(__name__)
app.secret_key = "a_very_random_and_secret_string_12345"

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///blog.db'
db = SQLAlchemy(app)

UPLOAD_FOLDER = 'static/uploads/'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER


# Helper function to check for allowed file types
def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# ==================== API ROUTES ====================

# First API endpoint ahe
@app.route('/api/posts', methods=['GET'])
def get_posts_api():

    all_posts = Post.query.all()

    posts_list = []
    for post in all_posts:
        post_data = {
            'id': post.id,
            'title': post.title,
            'content': post.content,
            'author_username': post.author.username
            # Note: We are sending the username, not the whole author object
        }
        posts_list.append(post_data)

    # 3. Use 'jsonify' to convert list into JSON response.
    return jsonify(posts_list)


@app.route('/api/posts/<int:post_id>', methods=['GET'])
def get_specific_post(post_id):
    post = Post.query.get_or_404(post_id)

    specific_post = {
        'title': post.title,
        'content': post.content,
        'categories': [category.name for category in post.categories],
        'author_username': post.author.username,
        'id': post.id
    }

    return jsonify(specific_post)


# ==================== Database ====================
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(120))
    posts = db.relationship('Post', backref='author', lazy=True)
    comments = db.relationship('Comment', backref='comment_author', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


post_categories = db.Table('post_categories',
                           db.Column('post_id', db.Integer, db.ForeignKey(
                               'post.id'), primary_key=True),
                           db.Column('category_id', db.Integer, db.ForeignKey(
                               'category.id'), primary_key=True)
                           )


# 2. Create the Category model
class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)

    def __repr__(self):
        return f'<Category {self.name}>'


class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(80), unique=True, nullable=False)
    content = db.Column(db.Text, unique=True, nullable=False)
    image_file = db.Column(db.String(120), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    comments = db.relationship(
        'Comment', backref='parent_post', lazy=True, cascade="all, delete-orphan")

    # Add the new many-to-many relationship
    # 'secondary=post_categories' tells SQLAlchemy to use our helper table.
    categories = db.relationship('Category', secondary=post_categories,
                                 backref=db.backref('posts', lazy='dynamic'))


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.Text, nullable=False)
    # This stores the ID of the user who wrote the comment
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    # This stores the ID of the post the comment belongs to
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)


# ==================== Routes ====================
@app.route("/")
def home():
    # Query the database to get all posts.
    # We can order them by date in the future, but for now, this is fine.
    all_posts = Post.query.all()

    return render_template('home.html', posts=all_posts)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if "user_id" in session:
        return redirect(url_for('home'))

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        existing_user = User.query.filter_by(username=username).first()

        if existing_user:
            flash("That username is already taken please choose another one", 'danger')
            return redirect(url_for('register'))

        new_user = User(username=username)
        new_user.set_password(password)

        db.session.add(new_user)
        db.session.commit()

        flash("account is successfully create you can now log in.", 'success')
        return redirect(url_for('login'))

    return render_template("register.html")


@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect(url_for('home'))

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            session['user_id'] = user.id
            flash("logged in successfully", 'success')
            return redirect(url_for('home'))

        else:
            flash("Invalid username or Password. Please try again.", 'danger')
            return redirect(url_for('login'))

    return render_template("login.html")


@app.route('/profile/<string:username>')
def user_profile(username):
    # Query the User table to find the user by their username.
    # Use .first_or_404() to automatically handle cases where the user doesn't exist.
    user = User.query.filter_by(username=username).first_or_404()

    # The 'user' object now contains the user's details and, thanks to our
    # relationship, a list of all their posts in 'user.posts'.

    # Render a new template and pass the entire 'user' object to it.
    return render_template('profile.html', user=user)


@app.route('/post/new', methods=['GET', 'POST'])
def create_post():
    # --- Route Protection ---
    # Check if a user is logged in. If not, redirect them to the login page.
    if 'user_id' not in session:
        flash('Please log in to create a post.', 'danger')
        return redirect(url_for('login'))

    if request.method == 'POST':
        title = request.form['title']
        content = request.form['content']

        # Get the author's ID from the session
        author_id = session['user_id']

        # Create a new Post object and link it to the author
        new_post = Post(title=title, content=content, user_id=author_id)

        # --- File Upload Logic ---
        if 'post_image' in request.files:
            file = request.files['post_image']
            # If the user does not select a file, the browser submits an empty file without a filename.
            if file and file.filename != '' and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                new_post.image_file = filename  # Save the filename to the DB

        # Get the list of selected category IDs from the form
        category_ids = request.form.getlist('categories')
        for cat_id in category_ids:
            category = Category.query.get(int(cat_id))
            # Magically adds to the relationship
            new_post.categories.append(category)

        # Add to the database
        db.session.add(new_post)
        db.session.commit()

        flash('Your post has been created!', 'success')
        # Redirect the user to the homepage to see their new post
        return redirect(url_for('home'))

    # Fetch all categories to display in the form
    all_categories = Category.query.all()
    return render_template('create_post.html', categories=all_categories)


@app.route('/post/<int:post_id>')
def post_detail(post_id):
    # Query the database to find the post with the matching ID.
    # .get_or_404() is a handy Flask-SQLAlchemy method. It either gets the
    # post or automatically returns a 404 Not Found error if the ID doesn't exist.
    post = Post.query.get_or_404(post_id)

    return render_template('post_detail.html', post=post)


@app.route('/post/<int:post_id>/edit', methods=['GET', 'POST'])
def edit_post(post_id):
    post = Post.query.get_or_404(post_id)

    # --- AUTHORIZATION CHECK ---
    # 1. Session madhun user_id get kara
    logged_in_user_id = session.get('user_id')

    # 2. Check kara ki user logged in ahe ka aani to post cha author ahe ka
    #    post.user_id he post koni lihila tyacha ID ahe.
    if not logged_in_user_id or logged_in_user_id != post.user_id:
        abort(403)  # Forbidden error

    # Baki code adhi sarkhach
    if request.method == 'POST':
        post.title = request.form['title']
        post.content = request.form['content']

        # Clear existing categories and add the new ones
        post.categories.clear()
        category_ids = request.form.getlist('categories')
        for cat_id in category_ids:
            category = Category.query.get(int(cat_id))
            post.categories.append(category)

        db.session.commit()
        flash('Your post has been updated!', 'success')
        return redirect(url_for('post_detail', post_id=post.id))

    return render_template('edit_post.html', post=post)


@app.route('/post/<int:post_id>/delete', methods=['POST'])
def delete_post(post_id):
    post = Post.query.get_or_404(post_id)

    # --- AUTHORIZATION CHECK (Same as above) ---
    logged_in_user_id = session.get('user_id')
    if not logged_in_user_id or logged_in_user_id != post.user_id:
        abort(403)

    db.session.delete(post)
    db.session.commit()

    flash('Your post has been deleted.', 'success')
    return redirect(url_for('home'))


@app.route('/post/<int:post_id>/comment', methods=['POST'])
def add_comment(post_id):
    # Check if user is logged in
    if 'user_id' not in session:
        flash('You must be logged in to comment.', 'danger')
        return redirect(url_for('login'))

    # Get the text from the form
    comment_text = request.form['comment_text']

    # Get the logged-in user's ID from the session
    user_id = session['user_id']

    # Create a new Comment object
    new_comment = Comment(text=comment_text, user_id=user_id, post_id=post_id)

    # Add to database
    db.session.add(new_comment)
    db.session.commit()

    flash('Your comment has been added.', 'success')
    return redirect(url_for('post_detail', post_id=post_id))


@app.route('/add_categories')
def add_categories():
    try:
        cat1 = Category(name='Technology')
        cat2 = Category(name='Python')
        cat3 = Category(name='Travel')
        db.session.add_all([cat1, cat2, cat3])
        db.session.commit()
        return "Categories added!"
    except:
        return "Categories might already exist."


@app.route('/logout')
def logout():
    session.pop('user_id', None)
    flash('You have been Log out', 'info')
    return redirect(url_for('login'))


# This function makes a variable available to all templates
@app.context_processor
def inject_user():
    user_id = session.get('user_id')
    if user_id:
        # If a user is logged in, find their user object in the DB
        # and make it available as 'current_user' in templates.
        user = User.query.get(user_id)
        return dict(current_user=user)

    return dict(current_user=None)  # Otherwise, 'current_user' will be None.


if __name__ == '__main__':
    app.run(debug=True)
