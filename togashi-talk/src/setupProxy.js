const { BlockList } = require('node:net');
const { createProxyMiddleware } = require('http-proxy-middleware');

module.exports = function setupProxy(app) {
  const target = process.env.TOGASHI_DEV_BACKEND;
  if (!target || !/^http:\/\/127\.0\.0\.1:\d+$/.test(target)) return;
  const [address, prefix] = process.env.TOGASHI_DEV_SUBNET.split('/');
  const subnet = new BlockList();
  subnet.addSubnet(address, Number(prefix));

  const forward = createProxyMiddleware({ target, changeOrigin: true, logLevel: 'warn' });
  app.use((request, response, next) => {
    const [hostname, port] = (request.headers.host || '').split(':');
    const hostMatches = hostname === address || (address === '127.0.0.1' && hostname === 'localhost');
    const portMatches = (port || '80') === String(request.socket.localPort);
    const peer = request.socket.remoteAddress?.replace(/^::ffff:/, '');
    if (!hostMatches || !portMatches || !peer || !subnet.check(peer)) {
      return response.status(403).json({ message: '起動時に表示されたURLを、同じネットワークから開いてください。' });
    }
    if (!request.path.startsWith('/api/')) return next();
    const origin = request.headers.origin;
    // この画面からの操作かを確かめてから、APIのポートからの操作として送る。
    if (origin && origin !== 'http://' + request.headers.host) {
      return response.status(403).json({ message: 'チャット画面から操作してください。' });
    }
    if (origin) request.headers.origin = target;
    return forward(request, response, next);
  });
};
