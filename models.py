from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class MenuItem(db.Model):
    __tablename__ = 'menu_items'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(300), default='')
    price = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50), nullable=False)  # Starter, Main, Dessert, Beverage
    image_url = db.Column(db.String(300), default='')
    dietary_tags = db.Column(db.String(200), default='')  # comma-separated: vegetarian, vegan, gluten-free, spicy
    stock = db.Column(db.Integer, default=50)
    active = db.Column(db.Boolean, default=True)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'price': self.price,
            'category': self.category,
            'image_url': self.image_url,
            'dietary_tags': [t.strip() for t in self.dietary_tags.split(',') if t.strip()] if self.dietary_tags else [],
            'stock': self.stock,
            'active': self.active
        }

class Table(db.Model):
    __tablename__ = 'tables'
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.Integer, unique=True, nullable=False)
    seats = db.Column(db.Integer, nullable=False)
    state = db.Column(db.String(20), default='available')  # available, reserved, occupied, needs_cleaning

    def to_dict(self):
        return {
            'id': self.id,
            'number': self.number,
            'seats': self.seats,
            'state': self.state
        }

class Reservation(db.Model):
    __tablename__ = 'reservations'
    id = db.Column(db.Integer, primary_key=True)
    table_id = db.Column(db.Integer, db.ForeignKey('tables.id'), nullable=False)
    customer_name = db.Column(db.String(100), nullable=False)
    party_size = db.Column(db.Integer, nullable=False)
    date = db.Column(db.Date, nullable=False)
    time_slot = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    table = db.relationship('Table', backref='reservations')

    def to_dict(self):
        return {
            'id': self.id,
            'table_id': self.table_id,
            'table_number': self.table.number,
            'customer_name': self.customer_name,
            'party_size': self.party_size,
            'date': self.date.isoformat(),
            'time_slot': self.time_slot,
            'created_at': self.created_at.isoformat()
        }

class Order(db.Model):
    __tablename__ = 'orders'
    id = db.Column(db.Integer, primary_key=True)
    table_id = db.Column(db.Integer, db.ForeignKey('tables.id'), nullable=True)
    status = db.Column(db.String(20), default='new')  # new, preparing, ready
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    items = db.relationship('OrderItem', backref='order', cascade='all, delete-orphan')
    table = db.relationship('Table', backref='orders')

    def to_dict(self):
        return {
            'id': self.id,
            'table_id': self.table_id,
            'table_number': self.table.number if self.table else None,
            'status': self.status,
            'created_at': self.created_at.isoformat(),
            'items': [item.to_dict() for item in self.items]
        }

class OrderItem(db.Model):
    __tablename__ = 'order_items'
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False)
    menu_item_id = db.Column(db.Integer, db.ForeignKey('menu_items.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    price = db.Column(db.Float, nullable=False)
    menu_item = db.relationship('MenuItem')

    def to_dict(self):
        return {
            'id': self.id,
            'menu_item_id': self.menu_item_id,
            'menu_item_name': self.menu_item.name if self.menu_item else 'Unknown',
            'quantity': self.quantity,
            'price': self.price
        }

class Feedback(db.Model):
    __tablename__ = 'feedback'
    id = db.Column(db.Integer, primary_key=True)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.String(500), default='')
    needs_review = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'rating': self.rating,
            'comment': self.comment,
            'needs_review': self.needs_review,
            'created_at': self.created_at.isoformat()
        }
