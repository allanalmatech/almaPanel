def application(_environ, start_response):
    body = b'python-runtime-ok\n'
    start_response('200 OK', [('Content-Type', 'text/plain'),
                              ('Content-Length', str(len(body)))])
    return [body]
