from flask import Flask, render_template, jsonify, request, send_file
from models import db, MenuItem, Table, Reservation, Order, OrderItem, Feedback
from datetime import datetime, date
import os
import io

def create_app():
    app = Flask(__name__)
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///restaurant.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = 'restaurant-secret-key-change-in-production'

    db.init_app(app)

    with app.app_context():
        db.create_all()
        seed_database()

    # ==================== PAGE ROUTES ====================

    @app.route('/')
    def index():
        return render_template('index.html')

    @app.route('/staff')
    def staff():
        return render_template('staff.html')

    @app.route('/admin')
    def admin():
        return render_template('admin.html')

    # ==================== MENU APIs ====================

    @app.route('/api/menu')
    def get_menu():
        category = request.args.get('category', None)
        if category and category != 'all':
            items = MenuItem.query.filter_by(category=category, active=True).all()
        else:
            items = MenuItem.query.filter_by(active=True).all()
        return jsonify([item.to_dict() for item in items])

    @app.route('/api/menu/<int:item_id>', methods=['PUT'])
    def update_menu_item(item_id):
        item = MenuItem.query.get_or_404(item_id)
        data = request.get_json()
        if 'stock' in data:
            item.stock = data['stock']
        if 'name' in data:
            item.name = data['name']
        if 'price' in data:
            item.price = data['price']
        if 'description' in data:
            item.description = data['description']
        if 'category' in data:
            item.category = data['category']
        if 'dietary_tags' in data:
            item.dietary_tags = data['dietary_tags']
        if 'active' in data:
            item.active = data['active']
        if 'image_url' in data:
            item.image_url = data['image_url']
        db.session.commit()
        return jsonify(item.to_dict())

    @app.route('/api/menu', methods=['POST'])
    def create_menu_item():
        data = request.get_json()
        item = MenuItem(
            name=data['name'],
            description=data.get('description', ''),
            price=data['price'],
            category=data['category'],
            image_url=data.get('image_url', ''),
            dietary_tags=data.get('dietary_tags', ''),
            stock=data.get('stock', 50),
            active=data.get('active', True)
        )
        db.session.add(item)
        db.session.commit()
        return jsonify(item.to_dict()), 201

    @app.route('/api/menu/<int:item_id>', methods=['DELETE'])
    def delete_menu_item(item_id):
        item = MenuItem.query.get_or_404(item_id)
        db.session.delete(item)
        db.session.commit()
        return jsonify({'message': 'Item deleted'})

    # ==================== TABLE APIs ====================

    @app.route('/api/tables')
    def get_tables():
        tables = Table.query.all()
        return jsonify([t.to_dict() for t in tables])

    @app.route('/api/tables/<int:table_id>', methods=['PUT'])
    def update_table(table_id):
        table = Table.query.get_or_404(table_id)
        data = request.get_json()
        if 'state' in data:
            table.state = data['state']
        db.session.commit()
        return jsonify(table.to_dict())

    # ==================== RESERVATION APIs ====================

    @app.route('/api/reservations')
    def get_reservations():
        reservations = Reservation.query.order_by(Reservation.created_at.desc()).all()
        return jsonify([r.to_dict() for r in reservations])

    @app.route('/api/reservations/check')
    def check_reservation():
        table_id = request.args.get('table_id', type=int)
        date_str = request.args.get('date')
        time_slot = request.args.get('time_slot')
        existing = Reservation.query.filter_by(
            table_id=table_id,
            date=date.fromisoformat(date_str),
            time_slot=time_slot
        ).first()
        if existing:
            return jsonify({'available': False, 'message': 'This table is already booked for this time slot.'})
        return jsonify({'available': True})

    @app.route('/api/reservations', methods=['POST'])
    def create_reservation():
        data = request.get_json()
        table = Table.query.get_or_404(data['table_id'])
        res_date = date.fromisoformat(data['date'])

        # Collision detection
        existing = Reservation.query.filter_by(
            table_id=data['table_id'],
            date=res_date,
            time_slot=data['time_slot']
        ).first()
        if existing:
            return jsonify({'error': 'This table is already booked for this time slot.'}), 409

        if data['party_size'] > table.seats:
            return jsonify({'error': 'Party size exceeds table capacity.'}), 400

        reservation = Reservation(
            table_id=data['table_id'],
            customer_name=data['customer_name'],
            party_size=data['party_size'],
            date=res_date,
            time_slot=data['time_slot']
        )
        table.state = 'reserved'
        db.session.add(reservation)
        db.session.commit()
        return jsonify(reservation.to_dict()), 201

    # ==================== ORDER APIs ====================

    @app.route('/api/orders')
    def get_orders():
        status = request.args.get('status', None)
        if status:
            orders = Order.query.filter_by(status=status).order_by(Order.created_at.asc()).all()
        else:
            orders = Order.query.order_by(Order.created_at.desc()).all()
        return jsonify([o.to_dict() for o in orders])

    @app.route('/api/orders', methods=['POST'])
    def create_order():
        data = request.get_json()
        order = Order(table_id=data.get('table_id'))
        db.session.add(order)
        db.session.flush()

        for item_data in data['items']:
            menu_item = MenuItem.query.get(item_data['menu_item_id'])
            if not menu_item:
                db.session.rollback()
                return jsonify({'error': f'Menu item {item_data["menu_item_id"]} not found.'}), 404
            if menu_item.stock < item_data['quantity']:
                db.session.rollback()
                return jsonify({'error': f'Insufficient stock for {menu_item.name}.'}), 400
            # Deduct stock
            menu_item.stock -= item_data['quantity']
            order_item = OrderItem(
                order_id=order.id,
                menu_item_id=menu_item.id,
                quantity=item_data['quantity'],
                price=menu_item.price
            )
            db.session.add(order_item)

        db.session.commit()
        return jsonify(order.to_dict()), 201

    @app.route('/api/orders/<int:order_id>', methods=['PUT'])
    def update_order(order_id):
        order = Order.query.get_or_404(order_id)
        data = request.get_json()
        if 'status' in data:
            order.status = data['status']
        db.session.commit()
        return jsonify(order.to_dict())

    @app.route('/api/orders/<int:order_id>/receipt')
    def get_receipt(order_id):
        order = Order.query.get_or_404(order_id)
        subtotal = sum(item.price * item.quantity for item in order.items)
        cgst = subtotal * 0.025  # 2.5% CGST
        sgst = subtotal * 0.025  # 2.5% SGST
        gst = cgst + sgst  # Total 5% GST
        total = subtotal + gst

        receipt = io.StringIO()
        receipt.write("=" * 45 + "\n")
        receipt.write("       La Maison Restaurant\n")
        receipt.write("       GSTIN: 22AAAAA0000A1Z5\n")
        receipt.write("=" * 45 + "\n\n")
        receipt.write(f"Order #{order.id}\n")
        receipt.write(f"Date: {order.created_at.strftime('%Y-%m-%d %H:%M:%S')}\n")
        if order.table:
            receipt.write(f"Table: {order.table.number}\n")
        receipt.write(f"Status: {order.status.upper()}\n\n")
        receipt.write("-" * 45 + "\n")
        receipt.write(f"{'Item':<22} {'Qty':>4} {'Price':>8} {'Total':>8}\n")
        receipt.write("-" * 45 + "\n")
        for item in order.items:
            item_total = item.price * item.quantity
            dish_name = item.menu_item.name if item.menu_item else 'Unknown'
            receipt.write(f"{dish_name:<22} {item.quantity:>4} ₹{item.price:>7.2f} ₹{item_total:>8.2f}\n")
        receipt.write("-" * 45 + "\n")
        receipt.write(f"{'Subtotal:':<35} ₹{subtotal:>8.2f}\n")
        receipt.write(f"{'CGST (2.5%):':<35} ₹{cgst:>8.2f}\n")
        receipt.write(f"{'SGST (2.5%):':<35} ₹{sgst:>8.2f}\n")
        receipt.write("=" * 45 + "\n")
        receipt.write(f"{'TOTAL:':<35} ₹{total:>8.2f}\n")
        receipt.write("=" * 45 + "\n\n")
        receipt.write("Thank you for dining with us!\n")
        receipt.write("Please visit again.\n")

        return send_file(
            io.BytesIO(receipt.getvalue().encode('utf-8')),
            mimetype='text/plain',
            as_attachment=True,
            download_name=f'receipt_order_{order_id}.txt'
        )

    # ==================== FEEDBACK APIs ====================

    @app.route('/api/feedback')
    def get_feedback():
        feedbacks = Feedback.query.order_by(Feedback.created_at.desc()).all()
        return jsonify([f.to_dict() for f in feedbacks])

    @app.route('/api/feedback', methods=['POST'])
    def create_feedback():
        data = request.get_json()
        rating = data['rating']
        feedback = Feedback(
            rating=rating,
            comment=data.get('comment', ''),
            needs_review=rating <= 3
        )
        db.session.add(feedback)
        db.session.commit()
        return jsonify(feedback.to_dict()), 201

    # ==================== ANALYTICS APIs ====================

    @app.route('/api/analytics')
    def get_analytics():
        # Total revenue
        all_orders = Order.query.all()
        total_revenue = sum(
            sum(item.price * item.quantity for item in order.items)
            for order in all_orders
        )

        # Active bookings
        today = date.today()
        active_bookings = Reservation.query.filter_by(date=today).count()

        # Average rating
        all_feedback = Feedback.query.all()
        avg_rating = sum(f.rating for f in all_feedback) / len(all_feedback) if all_feedback else 0

        # Top selling dishes
        from collections import defaultdict
        sales = defaultdict(float)
        for order in all_orders:
            for item in order.items:
                dish_name = item.menu_item.name if item.menu_item else 'Unknown'
                sales[dish_name] += item.price * item.quantity
        top_dishes = sorted(sales.items(), key=lambda x: x[1], reverse=True)[:5]

        # Feedback needing review
        review_feedback = Feedback.query.filter_by(needs_review=True).order_by(Feedback.created_at.desc()).all()

        return jsonify({
            'total_revenue': round(total_revenue, 2),
            'active_bookings': active_bookings,
            'avg_rating': round(avg_rating, 1),
            'total_orders': len(all_orders),
            'total_feedback': len(all_feedback),
            'top_dishes': [{'name': name, 'revenue': round(rev, 2)} for name, rev in top_dishes],
            'review_feedback': [f.to_dict() for f in review_feedback]
        })

    return app

def seed_database():
    """Seed the database with comprehensive Indian restaurant menu data."""
    # Purge old menu items and related data for a clean slate
    db.session.query(OrderItem).delete()
    db.session.query(Order).delete()
    db.session.query(Reservation).delete()
    db.session.query(Feedback).delete()
    db.session.query(MenuItem).delete()
    db.session.query(Table).delete()
    db.session.commit()

    # ==================== 54 INDIAN MENU ITEMS ====================
    menu_data = [
        # --- Soups & Starters (Veg) ---
        MenuItem(name='Tomato Dhaniya Shorba', description='A tangy and aromatic tomato soup infused with fresh coriander leaves and cumin seeds', price=120, category='Veg Starters', image_url='https://images.unsplash.com/photo-1547592166-23ac45744acd?w=400', dietary_tags='Veg,Vegan', stock=40),
        MenuItem(name='Sweet Corn Veg Soup', description='Creamy sweet corn soup loaded with fresh vegetables and a hint of pepper', price=130, category='Veg Starters', image_url='https://images.unsplash.com/photo-1547592166-23ac45744acd?w=400', dietary_tags='Veg', stock=35),
        MenuItem(name='Paneer Tikka Angara', description='Char-grilled cottage cheese marinated in spiced yogurt, cooked in a tandoor', price=260, category='Veg Starters', image_url='https://images.unsplash.com/photo-1567188040759-fb8a883dc6d8?w=400', dietary_tags='Veg,Bestseller', stock=30),
        MenuItem(name='Crispy Chilli Baby Corn', description='Crispy fried baby corn tossed in a sweet and spicy chilli sauce with onions and capsicum', price=210, category='Veg Starters', image_url='https://images.unsplash.com/photo-1562565652-a0d8f0c59eb1?w=400', dietary_tags='Veg,Vegan,Spicy', stock=25),
        MenuItem(name='Gobi 65', description='Crispy deep-fried cauliflower florets seasoned with Kashmiri chilli and spices', price=190, category='Veg Starters', image_url='https://images.unsplash.com/photo-1567188040759-fb8a883dc6d8?w=400', dietary_tags='Veg,Vegan,Spicy', stock=30),
        MenuItem(name='Hara Bhara Kebab', description='Pan-fried patties made from pureed spinach, paneer, and nuts with aromatic spices', price=220, category='Veg Starters', image_url='https://images.unsplash.com/photo-1606491956689-2ea866880c46?w=400', dietary_tags='Veg', stock=28),
        MenuItem(name='Mushroom Pepper Fry', description='Fresh mushrooms stir-fried with bell peppers, curry leaves, and South Indian spices', price=240, category='Veg Starters', image_url='https://images.unsplash.com/photo-1583032015879-e5022cb87c3b?w=400', dietary_tags='Veg,Vegan,Spicy', stock=0),
        MenuItem(name='Stuffed Tandoori Aloo', description='Baby potatoes stuffed with spiced paneer and mint chutney, baked in tandoor', price=230, category='Veg Starters', image_url='https://images.unsplash.com/photo-1606491956689-2ea866880c46?w=400', dietary_tags='Veg', stock=32),

        # --- Starters (Non-Veg) ---
        MenuItem(name='Hot & Sour Chicken Soup', description='Classic tangy and spicy soup with tender chicken pieces, vinegar, and soy sauce', price=150, category='Non-Veg Starters', image_url='https://images.unsplash.com/photo-1547592166-23ac45744acd?w=400', dietary_tags='Non-Veg,Spicy', stock=35),
        MenuItem(name='Apollo Fish', description='Whole fish coated in spicy gram flour batter, deep-fried to golden perfection', price=320, category='Non-Veg Starters', image_url='https://images.unsplash.com/photo-1580476262798-bddd9f4b7369?w=400', dietary_tags='Non-Veg,Spicy', stock=20),
        MenuItem(name='Chicken 65', description='Deep-fried spicy chicken bites marinated in ginger, garlic, and red chilli', price=280, category='Non-Veg Starters', image_url='https://images.unsplash.com/photo-1610057099443-fde6c99db9e1?w=400', dietary_tags='Non-Veg,Spicy,Bestseller', stock=30),
        MenuItem(name='Tandoori Murgh', description='Classic chicken marinated in yogurt and tandoori masala, slow-cooked in clay oven', price=580, category='Non-Veg Starters', image_url='https://images.unsplash.com/photo-1599487488170-d1149a83caef?w=400', dietary_tags='Non-Veg,Bestseller', stock=15),
        MenuItem(name='Chicken Majestic', description='Boneless chicken skewers marinated in herbs and grilled in tandoor with bell peppers', price=290, category='Non-Veg Starters', image_url='https://images.unsplash.com/photo-1599487488170-d1149a83caef?w=400', dietary_tags='Non-Veg', stock=25),
        MenuItem(name='Mutton Seekh Kebab', description='Minced lamb mixed with herbs and spices, grilled on skewers in tandoor', price=380, category='Non-Veg Starters', image_url='https://images.unsplash.com/photo-1603360946369-dc9bb6258143?w=400', dietary_tags='Non-Veg,Bestseller', stock=20),
        MenuItem(name='Loose Prawns', description='Jumbo prawns marinated in spicy masala and flame-grilled to perfection', price=360, category='Non-Veg Starters', image_url='https://images.unsplash.com/photo-1565680018434-b513d5e5fd47?w=400', dietary_tags='Non-Veg,Spicy', stock=0),
        MenuItem(name='Tangdi Kebab', description='Chicken drumsticks marinated in aromatic spices and cooked in tandoor until tender', price=310, category='Non-Veg Starters', image_url='https://images.unsplash.com/photo-1599487488170-d1149a83caef?w=400', dietary_tags='Non-Veg', stock=22),

        # --- Main Course (Veg Curries) ---
        MenuItem(name='Paneer Butter Masala', description='Soft paneer cubes in a rich, creamy tomato-butter gravy with warm spices', price=280, category='Veg Mains', image_url='https://images.unsplash.com/photo-1631452180519-c014fe946bc7?w=400', dietary_tags='Veg,Bestseller', stock=35),
        MenuItem(name='Kadai Paneer', description='Paneer cooked with onions, tomatoes, and bell peppers in a thick kadai masala', price=270, category='Veg Mains', image_url='https://images.unsplash.com/photo-1631452180519-c014fe946bc7?w=400', dietary_tags='Veg,Spicy', stock=30),
        MenuItem(name='Kaju Masala', description='Cashew-based creamy gravy with paneer cubes, cream, and aromatic spices', price=310, category='Veg Mains', image_url='https://images.unsplash.com/photo-1601050690597-df0568f70950?w=400', dietary_tags='Veg', stock=25),
        MenuItem(name='Palak Paneer', description='Soft paneer cubes in a smooth spinach gravy tempered with garlic and ginger', price=260, category='Veg Mains', image_url='https://images.unsplash.com/photo-1601050690597-df0568f70950?w=400', dietary_tags='Veg,Bestseller', stock=30),
        MenuItem(name='Dal Tadka', description='Yellow lentils cooked to perfection and tempered with cumin, mustard seeds, and ghee', price=180, category='Veg Mains', image_url='https://images.unsplash.com/photo-1585937421612-70a008356fbe?w=400', dietary_tags='Veg,Vegan', stock=40),
        MenuItem(name='Dal Makhani', description='Black lentils slow-cooked overnight with butter, cream, and aromatic spices', price=230, category='Veg Mains', image_url='https://images.unsplash.com/photo-1585937421612-70a008356fbe?w=400', dietary_tags='Veg,Bestseller', stock=35),
        MenuItem(name='Malai Kofta', description='Deep-fried paneer and potato dumplings in a rich, creamy cashew-tomato gravy', price=290, category='Veg Mains', image_url='https://images.unsplash.com/photo-1601050690597-df0568f70950?w=400', dietary_tags='Veg', stock=25),
        MenuItem(name='Nizami Handi (Veg)', description='Mixed vegetables slow-cooked in a clay pot with yogurt and Nizami spices', price=250, category='Veg Mains', image_url='https://images.unsplash.com/photo-1567188040759-fb8a883dc6d8?w=400', dietary_tags='Veg', stock=28),

        # --- Main Course (Non-Veg Curries) ---
        MenuItem(name='Old Delhi Butter Chicken', description='Tandoori chicken in a velvety tomato-butter gravy with fenugreek and cream', price=360, category='Non-Veg Mains', image_url='https://images.unsplash.com/photo-1603894584373-5ac82b2ae398?w=400', dietary_tags='Non-Veg,Bestseller', stock=30),
        MenuItem(name='Chicken Tikka Masala', description='Grilled chicken tikka pieces in a spiced onion-tomato masala gravy', price=350, category='Non-Veg Mains', image_url='https://images.unsplash.com/photo-1603894584373-5ac82b2ae398?w=400', dietary_tags='Non-Veg,Bestseller', stock=30),
        MenuItem(name='Andhra Spicy Chicken Curry', description='Chicken cooked in fiery Andhra-style red chilli gravy with traditional spices', price=330, category='Non-Veg Mains', image_url='https://images.unsplash.com/photo-1565557623262-b51c2513a641?w=400', dietary_tags='Non-Veg,Spicy', stock=25),
        MenuItem(name='Gongura Mutton', description='Tender mutton cooked with tangy sorrel leaves in a rich Andhra-style gravy', price=440, category='Non-Veg Mains', image_url='https://images.unsplash.com/photo-1544025162-d76694265947?w=400', dietary_tags='Non-Veg,Spicy', stock=18),
        MenuItem(name='Mutton Rogan Josh', description='Kashmiri-style lamb curry cooked with saffron, yogurt, and aromatic spices', price=450, category='Non-Veg Mains', image_url='https://images.unsplash.com/photo-1544025162-d76694265947?w=400', dietary_tags='Non-Veg,Bestseller', stock=15),
        MenuItem(name='Prawns Masala Curry', description='Fresh prawns cooked in a thick onion-tomato masala with coconut milk', price=420, category='Non-Veg Mains', image_url='https://images.unsplash.com/photo-1565680018434-b513d5e5fd47?w=400', dietary_tags='Non-Veg,Spicy', stock=20),
        MenuItem(name='Egg Masala', description='Boiled eggs in a spicy onion-tomato gravy with whole spices and herbs', price=210, category='Non-Veg Mains', image_url='https://images.unsplash.com/photo-1567188040759-fb8a883dc6d8?w=400', dietary_tags='Non-Veg', stock=30),

        # --- Biryanis & Rice ---
        MenuItem(name='Hyderabadi Chicken Dum Biryani', description='Aromatic basmati rice layered with spiced chicken, slow-cooked sealed in a heavy pot', price=320, category='Biryani & Rice', image_url='https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=400', dietary_tags='Non-Veg,Bestseller', stock=25),
        MenuItem(name='Special Boneless Chicken Biryani', description='Fragrant basmati rice with tender boneless chicken, saffron, and fried onions', price=360, category='Biryani & Rice', image_url='https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=400', dietary_tags='Non-Veg,Bestseller', stock=22),
        MenuItem(name='Mutton Fry Piece Biryani', description='Spiced mutton fry pieces layered with aromatic biryani rice and raita', price=420, category='Biryani & Rice', image_url='https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=400', dietary_tags='Non-Veg,Spicy', stock=18),
        MenuItem(name='Prawns Biryani', description='Succulent prawns layered with saffron-infused basmati rice and fried onions', price=440, category='Biryani & Rice', image_url='https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=400', dietary_tags='Non-Veg', stock=15),
        MenuItem(name='Paneer Tikka Biryani', description='Tandoori paneer pieces layered with spiced basmati rice and saffron milk', price=290, category='Biryani & Rice', image_url='https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=400', dietary_tags='Veg', stock=25),
        MenuItem(name='Gutti Vankaya Biryani', description='Basmati rice with potato-stuffed brinjal, tempered with whole spices', price=280, category='Biryani & Rice', image_url='https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=400', dietary_tags='Veg,Vegan', stock=20),
        MenuItem(name='Jeera Rice', description='Basmati rice tempered with cumin seeds, mustard seeds, and curry leaves', price=160, category='Biryani & Rice', image_url='https://images.unsplash.com/photo-1596797038530-2c107229654b?w=400', dietary_tags='Veg,Vegan', stock=40),
        MenuItem(name='Curd Rice with Tadka', description='Cool yogurt rice tempered with mustard seeds, curry leaves, and green chilli', price=140, category='Biryani & Rice', image_url='https://images.unsplash.com/photo-1596797038530-2c107229654b?w=400', dietary_tags='Veg', stock=35),

        # --- Indian Breads ---
        MenuItem(name='Butter Naan', description='Soft leavened bread baked in tandoor and brushed with melted butter', price=55, category='Breads', image_url='https://images.unsplash.com/photo-1565557623262-b51c2513a641?w=400', dietary_tags='Veg', stock=60),
        MenuItem(name='Garlic Naan', description='Tandoor-baked naan topped with fresh garlic and coriander leaves', price=70, category='Breads', image_url='https://images.unsplash.com/photo-1565557623262-b51c2513a641?w=400', dietary_tags='Veg,Bestseller', stock=55),
        MenuItem(name='Cheese Chilli Naan', description='Naan stuffed with melted cheese and finely chopped green chillies', price=95, category='Breads', image_url='https://images.unsplash.com/photo-1565557623262-b51c2513a641?w=400', dietary_tags='Veg,Spicy', stock=40),
        MenuItem(name='Tandoori Roti', description='Whole wheat flatbread baked crisp in a traditional clay tandoor oven', price=40, category='Breads', image_url='https://images.unsplash.com/photo-1604908176997-125f25cc6f3d?w=400', dietary_tags='Veg,Vegan', stock=70),
        MenuItem(name='Lachha Paratha', description='Flaky layered whole wheat paratha cooked on a griddle with ghee', price=65, category='Breads', image_url='https://images.unsplash.com/photo-1604908176997-125f25cc6f3d?w=400', dietary_tags='Veg,Vegan', stock=50),
        MenuItem(name='Aloo Kulcha', description='Soft leavened bread stuffed with spiced mashed potatoes, baked in tandoor', price=80, category='Breads', image_url='https://images.unsplash.com/photo-1604908176997-125f25cc6f3d?w=400', dietary_tags='Veg', stock=45),

        # --- Desserts & Beverages ---
        MenuItem(name='Sizzling Brownie with Ice Cream', description='Warm molten chocolate brownie served sizzling with vanilla ice cream', price=220, category='Desserts & Drinks', image_url='https://images.unsplash.com/photo-1564355808539-22f23e4fbb4e?w=400', dietary_tags='Veg', stock=20),
        MenuItem(name='Double Ka Meetha', description='Hyderabadi bread pudding made with toasted bread, saffron milk, and dry fruits', price=140, category='Desserts & Drinks', image_url='https://images.unsplash.com/photo-1567171466295-4afa63d45416?w=400', dietary_tags='Veg', stock=18),
        MenuItem(name='Apricot Delight', description='Layered apricot mousse with crushed biscuits and whipped cream', price=180, category='Desserts & Drinks', image_url='https://images.unsplash.com/photo-1488477181946-6428a0291777?w=400', dietary_tags='Veg', stock=15),
        MenuItem(name='Baked Gulab Jamun', description='Oven-baked soft gulab jamun soaked in rose-flavored sugar syrup', price=130, category='Desserts & Drinks', image_url='https://images.unsplash.com/photo-1666190077589-09d07215cb2f?w=400', dietary_tags='Veg,Bestseller', stock=25),
        MenuItem(name='Rasmalai', description='Soft cottage cheese discs soaked in sweet saffron-flavored milk with pistachios', price=160, category='Desserts & Drinks', image_url='https://images.unsplash.com/photo-1666190077589-09d07215cb2f?w=400', dietary_tags='Veg', stock=20),
        MenuItem(name='Thick Mango Lassi', description='Thick and creamy yogurt drink blended with sweet Alphonso mango pulp', price=120, category='Desserts & Drinks', image_url='https://images.unsplash.com/photo-1546173159-315724a31696?w=400', dietary_tags='Veg', stock=40),
        MenuItem(name='Masala Chaas / Buttermilk', description='Spiced buttermilk with cumin, ginger, and fresh coriander — a refreshing cooler', price=60, category='Desserts & Drinks', image_url='https://images.unsplash.com/photo-1560023907-5f339617ea30?w=400', dietary_tags='Veg', stock=50),
        MenuItem(name='Fresh Lime Soda', description='Freshly squeezed lime with soda, available in sweet or salted variation', price=80, category='Desserts & Drinks', image_url='https://images.unsplash.com/photo-1621263764928-df1444c5e859?w=400', dietary_tags='Veg,Vegan', stock=50),
        MenuItem(name='Masala Chai', description='Traditional Indian spiced tea brewed with cardamom, ginger, and cinnamon', price=50, category='Desserts & Drinks', image_url='https://images.unsplash.com/photo-1564890369478-c89ca6d9cde9?w=400', dietary_tags='Veg', stock=60),
    ]
    db.session.add_all(menu_data)

    # Tables
    tables_data = [
        Table(number=1, seats=2, state='available'),
        Table(number=2, seats=2, state='available'),
        Table(number=3, seats=4, state='available'),
        Table(number=4, seats=4, state='available'),
        Table(number=5, seats=4, state='available'),
        Table(number=6, seats=6, state='available'),
        Table(number=7, seats=6, state='available'),
        Table(number=8, seats=8, state='available'),
        Table(number=9, seats=2, state='available'),
        Table(number=10, seats=4, state='available'),
    ]
    db.session.add_all(tables_data)

    # Sample orders (with Indian dish prices)
    order1 = Order(table_id=3, status='new')
    db.session.add(order1)
    db.session.flush()
    # Will add after menu items are committed and IDs are known

    # Sample reservations
    db.session.add_all([
        Reservation(table_id=1, customer_name='Rahul Sharma', party_size=2, date=date.today(), time_slot='18:00'),
        Reservation(table_id=5, customer_name='Priya Patel', party_size=4, date=date.today(), time_slot='19:00'),
    ])

    # Sample feedback
    db.session.add_all([
        Feedback(rating=5, comment='Butter Chicken and Biryani were absolutely divine!', needs_review=False),
        Feedback(rating=4, comment='Great ambiance and authentic flavors. Will return.', needs_review=False),
        Feedback(rating=2, comment='Wait time was too long and food was lukewarm.', needs_review=True),
        Feedback(rating=1, comment='Disappointing service, order was completely wrong.', needs_review=True),
        Feedback(rating=3, comment='Food was okay but nothing extraordinary.', needs_review=True),
    ])

    db.session.commit()

    # Now add sample orders with correct menu item IDs
    butter_chicken = MenuItem.query.filter_by(name='Old Delhi Butter Chicken').first()
    paneer_butter = MenuItem.query.filter_by(name='Paneer Butter Masala').first()
    biryani = MenuItem.query.filter_by(name='Hyderabadi Chicken Dum Biryani').first()
    mango_lassi = MenuItem.query.filter_by(name='Thick Mango Lassi').first()
    dal_makhani = MenuItem.query.filter_by(name='Dal Makhani').first()
    butter_naan = MenuItem.query.filter_by(name='Butter Naan').first()

    if butter_chicken and biryani and mango_lassi and dal_makhani and paneer_butter and butter_naan:
        order1 = Order(table_id=3, status='new')
        db.session.add(order1)
        db.session.flush()
        db.session.add_all([
            OrderItem(order_id=order1.id, menu_item_id=butter_chicken.id, quantity=1, price=butter_chicken.price),
            OrderItem(order_id=order1.id, menu_item_id=mango_lassi.id, quantity=2, price=mango_lassi.price),
        ])

        order2 = Order(table_id=6, status='preparing')
        db.session.add(order2)
        db.session.flush()
        db.session.add_all([
            OrderItem(order_id=order2.id, menu_item_id=biryani.id, quantity=1, price=biryani.price),
            OrderItem(order_id=order2.id, menu_item_id=butter_naan.id, quantity=3, price=butter_naan.price),
        ])

        order3 = Order(table_id=1, status='ready')
        db.session.add(order3)
        db.session.flush()
        db.session.add_all([
            OrderItem(order_id=order3.id, menu_item_id=paneer_butter.id, quantity=1, price=paneer_butter.price),
            OrderItem(order_id=order3.id, menu_item_id=dal_makhani.id, quantity=1, price=dal_makhani.price),
        ])

        db.session.commit()

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True, host='0.0.0.0', port=5000)
