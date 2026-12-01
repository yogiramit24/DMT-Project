# Retailer–Distributor Management System with Data Mining

## 📌 Project Overview

The **Retailer–Distributor Management System** is a web-based application developed using Python Flask that simplifies and manages the distribution process between retailers and distributors.

The system provides separate interfaces for Admin, Retailers, and Distributors, allowing users to manage orders, track order statuses, and maintain organized distribution records.

It also incorporates data mining techniques to analyze business data, identify purchasing patterns, segment retailers, and predict product demand.

## 🎯 Objectives

- Simplify communication between retailers and distributors.
- Provide role-based access for different users.
- Manage and track orders efficiently.
- Maintain organized records using an SQLite database.
- Apply data mining techniques for business analysis.
- Improve inventory and distribution decision-making.

## 🛠️ Technologies Used

| Technology | Purpose |
|---|---|
| Python | Backend programming |
| Flask | Web application framework |
| HTML5 | Page structure |
| CSS3 | Styling and layout |
| JavaScript | Frontend interactivity |
| SQLite | Database management |
| Pandas & NumPy | Data processing |
| Scikit-learn | Machine learning |
| MLxtend | Association rule mining |

## 👥 User Roles

### 1. Admin
- Manage system users.
- Monitor retailers and distributors.
- View and manage overall order records.
- Monitor distribution activities.

### 2. Retailer
- Log in to a personal dashboard.
- Browse available products.
- Select products and quantities.
- Place orders with distributors.
- Track order status.

### 3. Distributor
- Access assigned orders.
- Review incoming retailer orders.
- Accept and process orders.
- Update order delivery status.

## 🔄 Order Management Workflow

1. Retailer logs into the system.
2. Retailer selects products and quantities.
3. An order is placed with a distributor.
4. Distributor reviews and accepts the order.
5. Distributor updates the order status.
6. Retailer tracks the order until delivery.

**Order Status Flow:**

`Pending → Accepted → Processing → Shipped → Delivered`

## 📊 Data Mining Techniques

The project incorporates the following data mining approaches:

### 1. Apriori Algorithm
Used for association rule mining to identify relationships between frequently purchased products and discover potential product recommendations.

### 2. K-Means Clustering
Used to segment retailers into different groups based on purchasing patterns and order behaviour.

### 3. Random Forest
Used for demand prediction by analyzing historical purchasing and sales data.

## 🗄️ Database

SQLite is used to store and manage application data, including:

- User information
- Retailer details
- Distributor details
- Product information
- Order records
- Order status updates

## ⚙️ Installation and Setup

### Prerequisites
- Python 3.x
- pip
- Git

### Step 1: Clone the Repository

```bash
git clone https://github.com/YOUR-USERNAME/YOUR-REPOSITORY.git
```

### Step 2: Navigate to the Project Directory

```bash
cd YOUR-REPOSITORY
```

### Step 3: Install Dependencies

```bash
py -m pip install flask pandas numpy scikit-learn mlxtend
```

### Step 4: Run the Application

```bash
py app.py
```

### Step 5: Open in Browser

Visit:

```text
http://127.0.0.1:5000/
```

## 🚀 Future Enhancements

- Real-time order tracking.
- Advanced inventory management.
- Improved demand forecasting.
- Interactive analytics dashboards.
- Automated product recommendations.
- Enhanced security and authentication.
- Integration with external distribution systems.

## 🎓 Project Information

**Project Title:** Retailer–Distributor Management System with Data Mining

**Domain:** Web Development and Data Mining

**Developed Using:** Python Flask, SQLite, HTML, CSS and JavaScript.

---

⭐ If you find this project interesting, consider giving the repository a star!
