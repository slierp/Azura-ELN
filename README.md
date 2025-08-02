# Azura ELN

Electronic Lab Notebook (ELN) and Advanced Planning and Scheduling (APS) software

Azura ELN integrates experiment management and task scheduling into one collaboration platform. Its functionalities are:
* Electronic Lab Notebook (ELN)
* Advanced Planning and Scheduling (APS)
* Facilities management
* Data export and reporting
* Support for internationalization
* Access security and data encryption

Source code coming soon...

# How to deploy Azura ELN 
Azura ELN uses a combination of Angular, Django and Postgres and can be deployed in any environment that is supported by these technologies. In this README we will use a Linux Ubuntu server environment, UWSGI for deploying the backend and Apache for deploying the frontend.

## Server requirements
* Postgres, UWSGI, Apache and Python installed
* A working setup for outgoing email
* Firewall and automatic updates enabled (recommended)

## Building the frontend, portal and backend
The frontend and portal can be built using the following command

`ng build --localize`

For the backend it is recommended to compile the code using Cython, using setup.py in the cython folder.

`python3 setup.py build_ext --inplace`

## Postgres setup example
Use commands such as in the example below to setup the Postgres user and database.

`sudo -u postgres psql`

`CREATE DATABASE example;`
`CREATE USER user WITH PASSWORD 'PASSWORD';`
`ALTER ROLE user SET client_encoding TO 'utf8';`
`ALTER ROLE user SET default_transaction_isolation TO 'read committed';`
`ALTER ROLE user SET timezone TO 'UTC';`
`GRANT ALL PRIVILEGES ON DATABASE example TO user;`
`ALTER DATABASE example OWNER TO user;`

## UWSGI setup example
Create a non-sudo account for running the UWSGI daemon and create a virtualenv in which Django can run.

`python3 -m virtualenv venv`

`source venv/bin/activate`

`pip install Django psycopg2 djangorestframework django-cors-headers PyJWT django-filter django-sslserver six multiprocess`

Copy the compiled backend files to a directory accessible to the non-sudo account, change the Django settings file to match the Postgres setup and then initialize the database using the following commands.

`python manage.py makemigrations`

`python manage.py migrate`

Create a UWGI daemon using the uwsgi.ini example to run the main Django application and a mule process for scheduling.mule. The mule daemon performs daily schedule updates.

## Apache setup example

Place the frontend and portal builds in the appropriate folder for Apache, making sure that your-domain/portal/ leads to the portal build. To prevent direct access to the frontend before user authentication has taken place, it is recommended to redirect the user if no authentication token is present. Django creates such tokens after user authentication, the values of which are set in its settings file. It is also recommended to install mod_authnz_jwt, to verify the authentication tokens before handing requests over to UWSGI. If the server is accessible outside the local network, then make sure that SSL is working.

(c) 2021-present Azura App (www.azura-eln.com)


