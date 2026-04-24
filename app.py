from flask import Flask, render_template, request, redirect, url_for
from flask_sqlalchemy import SQLAlchemy

app = Flask(__name__)

# Setup SQLite Database
app.config['SQLALCHEMY_DATABASE_DATABASE_URI'] = 'sqlite:///rates.db'
db = SQLAlchemy(app)

# Define the Rate model
class Rate(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item_name = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Float, nullable=False)

# Initialize database with some dummy data
with app.app_context():
    db.create_all()
    if not Rate.query.first():
        db.session.add_all([
            Rate(item_name="Apples", price=1.50),
            Rate(item_name="Bananas", price=0.75),
            Rate(item_name="Coffee", price=12.00)
        ])
        db.session.commit()

@app.route('/')
def index():
    rates = Rate.query.all()
    return render_template('index.html', rates=rates)

@app.route('/update', methods=['POST'])
def update():
    # Get data from the form
    item_id = request.form.get('id')
    new_price = request.form.get('price')
    
    # Update the database
    rate_to_update = Rate.query.get(item_id)
    if rate_to_update:
        rate_to_update.price = float(new_price)
        db.session.commit()
        
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(debug=True)