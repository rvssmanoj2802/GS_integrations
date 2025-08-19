# Likwid.AI Google Sheets Integration

A comprehensive Django-based application that integrates with Google Sheets for managing business data including leads, customers, vendors, products, inventory, employees, and assets.

## 🚀 Quick Start

1. **Clone and Setup**
git clone <repository-url>
cd leads_project
pip install -r requirements.txt


2. **Database Configuration**
Create MySQL database
mysql -u root -p
CREATE DATABASE google_sheets;

Run migrations
python manage.py migrate


3. **Start Server**
python manage.py runserver



4. **Start Ngrok** (in separate terminal)
ngrok http 8000


## 📊 Associated Google Sheets

The application uses the following Google Sheets for data storage and management:

| Entity | Google Sheet URL | Purpose |
|--------|------------------|---------|
| **Leads** | [https://docs.google.com/spreadsheets/d/1dDae4Yl-69wnsbDnTu6RbSn3FVUz-875GRTY0J9aXyM/edit?usp=sharing](https://docs.google.com/spreadsheets/d/1dDae4Yl-69wnsbDnTu6RbSn3FVUz-875GRTY0J9aXyM/edit?usp=sharing) | Sales leads and prospects management |
| **Customers** | [https://docs.google.com/spreadsheets/d/19is0TIdF6omBZBNjn5x9DBlPZUpd1wlY07qpk0M5ZTg/edit?usp=sharing](https://docs.google.com/spreadsheets/d/19is0TIdF6omBZBNjn5x9DBlPZUpd1wlY07qpk0M5ZTg/edit?usp=sharing) | Customer information and contacts |
| **Vendors** | [https://docs.google.com/spreadsheets/d/1W7xDx6mNXTR0qfz8TWHHLk-TbcBmL2sIkBy6z5T2RCs/edit?usp=sharing](https://docs.google.com/spreadsheets/d/1W7xDx6mNXTR0qfz8TWHHLk-TbcBmL2sIkBy6z5T2RCs/edit?usp=sharing) | Vendor and supplier management |
| **Products** | [https://docs.google.com/spreadsheets/d/1fPX7_pr0_Sr6_SZky3U46BmlAEUuTqubjnBT-nFM8xw/edit?usp=sharing](https://docs.google.com/spreadsheets/d/1fPX7_pr0_Sr6_SZky3U46BmlAEUuTqubjnBT-nFM8xw/edit?usp=sharing) | Product catalog and inventory |
| **Assets/Machines** | [https://docs.google.com/spreadsheets/d/1yhhJDUFZNBuF2yBi7FptjL7ODeU1izUI8MkLZLSI0kM/edit?usp=sharing](https://docs.google.com/spreadsheets/d/1yhhJDUFZNBuF2yBi7FptjL7ODeU1izUI8MkLZLSI0kM/edit?usp=sharing) | Machinery and asset tracking |
| **Production Employees** | [https://docs.google.com/spreadsheets/d/1mNT45pJxoRKKdRYdTCjO_dAmBYHRFvCKkRSW8JUWKTY/edit?usp=sharing](https://docs.google.com/spreadsheets/d/1mNT45pJxoRKKdRYdTCjO_dAmBYHRFvCKkRSW8JUWKTY/edit?usp=sharing) | Employee management and tracking |
| **Inventory Items** | [https://docs.google.com/spreadsheets/d/148s3p-XErfsKJw-MhnuJLErzutG6PE7tKPc7aJxDezU/edit?usp=sharing](https://docs.google.com/spreadsheets/d/148s3p-XErfsKJw-MhnuJLErzutG6PE7tKPc7aJxDezU/edit?usp=sharing) | Inventory items and stock levels |
| **Inventory Batches** | [https://docs.google.com/spreadsheets/d/1jlPIo6fiSS-kKtBUZeGmHxEeDT_0_5G8XCuAVU3SlcM/edit?usp=sharing](https://docs.google.com/spreadsheets/d/1jlPIo6fiSS-kKtBUZeGmHxEeDT_0_5G8XCuAVU3SlcM/edit?usp=sharing) | Batch tracking and management |

## ⚙️ Configuration Setup

### 1. **Environment Variables (.env)**

Create a `.env` file in your project root and update with your configuration:

.env
NGROK_URL=https://your-ngrok-url.ngrok-free.app/api
SECRET_KEY=your-secret-key-here
DEBUG=True

DB_NAME=google_sheets
DB_USER=root
DB_PASSWORD=your-mysql-password
DB_HOST=localhost
DB_PORT=3306


### 2. **Update Django Settings**

Your `settings.py` should load environment variables:

from dotenv import load_dotenv
import os

load_dotenv()

NGROK_URL = os.getenv('NGROK_URL', 'http://localhost:8000/api')
SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure-your-secret-key-here')
DEBUG = os.getenv('DEBUG', 'True').lower() == 'true'

DATABASES = {
'default': {
'ENGINE': 'django.db.backends.mysql',
'NAME': os.getenv('DB_NAME', 'google_sheets'),
'USER': os.getenv('DB_USER', 'root'),
'PASSWORD': os.getenv('DB_PASSWORD', 'your-password'),
'HOST': os.getenv('DB_HOST', 'localhost'),
'PORT': os.getenv('DB_PORT', '3306'),
}
}


## 🔐 Required Credentials

**Before running the application, you need:**

🔑 How to Get Google Service Account Credentials (credentials.json)
## Step 1: Create Google Cloud Project
Go to Google Cloud Console: https://console.cloud.google.com/

Create New Project:

Click the project dropdown at top

Click "New Project"

Enter project name: "Likwid-AI-Sheets" (or any name)

Click "CREATE"

Select your new project from the dropdown

## Step 2: Enable Required APIs
Go to APIs & Services > Library

Enable Google Sheets API:

Search for "Google Sheets API"

Click on it and click "ENABLE"

Enable Google Drive API (also needed):

Search for "Google Drive API"

Click on it and click "ENABLE"

## Step 3: Create Service Account
Go to APIs & Services > Credentials

Click "Create Credentials" > "Service account"

Fill out Service Account details:

Service account name: likwid-sheets-service

Service account ID: (auto-filled) likwid-sheets-service

Description: Service account for Likwid AI Google Sheets integration

Click "CREATE AND CONTINUE"

Skip role assignment (click "CONTINUE")

Skip user access (click "DONE")

## Step 4: Generate JSON Key File
Find your service account in the list

Click on the service account email

Go to the "KEYS" tab

Click "ADD KEY" > "Create new key"

Select "JSON" format (should be default)

Click "CREATE"

📁 File downloads automatically - this is your credentials.json!

example file of credentials.json
{
  "type": "service_account",
  "project_id": "",
  "private_key_id": "",
  "private_key": "-----BEGIN PRIVATE KEY-----\n-----END PRIVATE KEY-----\n",
  "client_email": "",
  "client_id": "",
  "auth_uri": "",
  "token_uri": "",
  "auth_provider_x509_cert_url": "",
  "client_x509_cert_url": "",
  "universe_domain": ""
}

