const http = require('http');
const fs = require('fs');

const socket = process.env.ALMA_APP_SOCKET;
if (!socket) throw new Error('ALMA_APP_SOCKET is required');
try { fs.unlinkSync(socket); } catch (error) { if (error.code !== 'ENOENT') throw error; }
http.createServer((_request, response) => {
    response.writeHead(200, {'content-type': 'text/plain'});
    response.end('node-runtime-ok\n');
}).listen(socket);
