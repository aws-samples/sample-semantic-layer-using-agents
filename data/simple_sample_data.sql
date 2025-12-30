-- Simple sample data for testing
USE northwind;

-- Insert sample categories
INSERT INTO categories (category_name, description) VALUES
('Beverages', 'Soft drinks, coffees, teas, beers, and ales'),
('Condiments', 'Sweet and savory sauces, relishes, spreads, and seasonings'),
('Dairy Products', 'Cheeses');

-- Insert sample customers
INSERT INTO customers (customer_id, company_name, contact_name, city, country) VALUES
('ALFKI', 'Alfreds Futterkiste', 'Maria Anders', 'Berlin', 'Germany'),
('ANATR', 'Ana Trujillo Emparedados y helados', 'Ana Trujillo', 'México D.F.', 'Mexico'),
('ANTON', 'Antonio Moreno Taquería', 'Antonio Moreno', 'México D.F.', 'Mexico');

-- Insert sample employees
INSERT INTO employees (first_name, last_name, title, city, country) VALUES
('Nancy', 'Davolio', 'Sales Representative', 'Seattle', 'USA'),
('Andrew', 'Fuller', 'Vice President, Sales', 'Tacoma', 'USA'),
('Janet', 'Leverling', 'Sales Representative', 'Kirkland', 'USA');

-- Insert sample suppliers
INSERT INTO suppliers (company_name, contact_name, city, country) VALUES
('Exotic Liquids', 'Charlotte Cooper', 'London', 'UK'),
('New Orleans Cajun Delights', 'Shelley Burke', 'New Orleans', 'USA'),
('Grandma Kellys Homestead', 'Regina Murphy', 'Ann Arbor', 'USA');

-- Insert sample products
INSERT INTO products (product_name, supplier_id, category_id, unit_price, units_in_stock) VALUES
('Chai', 1, 1, 18.00, 39),
('Chang', 1, 1, 19.00, 17),
('Aniseed Syrup', 1, 2, 10.00, 13);

-- Insert sample orders
INSERT INTO orders (customer_id, employee_id, order_date, ship_city, ship_country) VALUES
('ALFKI', 1, '1996-07-04', 'Berlin', 'Germany'),
('ANATR', 2, '1996-07-05', 'México D.F.', 'Mexico'),
('ANTON', 3, '1996-07-08', 'México D.F.', 'Mexico');

-- Insert sample order details
INSERT INTO order_details (order_id, product_id, unit_price, quantity, discount) VALUES
(1, 1, 18.00, 12, 0.0),
(1, 2, 19.00, 10, 0.0),
(2, 2, 19.00, 5, 0.0);