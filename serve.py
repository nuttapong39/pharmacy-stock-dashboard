"""รันด้วย waitress (production) — python serve.py"""
from waitress import serve

import app as app_module
import config


def main():
    settings = config.load()
    application = app_module.create_app(settings)
    print(f'Dashboard คลังยา: http://{settings.host}:{settings.port}')
    serve(application, host=settings.host, port=settings.port, threads=4, ident='pharmacy-stock-dashboard')


if __name__ == '__main__':
    main()
