def post_worker_init(worker):
    from delivery import start
    start(worker.wsgi)
