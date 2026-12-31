const { spawn } = require('node:child_process');
const { existsSync } = require('node:fs');
const { homedir, networkInterfaces } = require('node:os');
const { join, resolve } = require('node:path');
const { createInterface } = require('node:readline');

const app = resolve(__dirname, '..');
const home = process.env.USERPROFILE || homedir();
const ragRoot = resolve(process.env.RAG_ROOT || join(app, '..', 'Togashi-LLM'));
const bundledPython = join(home, '.cache', 'codex-runtimes', 'codex-primary-runtime', 'dependencies', 'python', 'python.exe');
const python = process.env.PYTHON_PATH ||
  (existsSync(bundledPython) ? bundledPython : process.platform === 'win32' ? 'python.exe' : 'python3');

const wifiName = /wi[- ]?fi|wireless|wlan|^wl/i;
const ethernetName = /ethernet|イーサネット|^eth|^en/i;
const virtualName = /virtual|vEthernet|WSL|Hyper-V|VMware|Docker|VPN|Tailscale/i;
const privateAddress = /^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)/;
const loopback = { address: '127.0.0.1', cidr: '127.0.0.1/32' };

function frontendNetwork() {
  if (process.argv.includes('--local')) return loopback;
  const selected = process.env.LAN_INTERFACE;
  const candidates = Object.entries(networkInterfaces()).filter(([name]) => selected
    ? name === selected
    : !virtualName.test(name) && (wifiName.test(name) || ethernetName.test(name)));
  candidates.sort(([a], [b]) => Number(wifiName.test(b)) - Number(wifiName.test(a)));
  for (const [name, addresses] of candidates) {
    const ipv4 = addresses.find(info => info.family === 'IPv4' && !info.internal
      && privateAddress.test(info.address) && info.cidr);
    if (ipv4) return { ...ipv4, name };
  }
  if (selected) throw new Error('LAN_INTERFACEで指定した接続にプライベートIPv4アドレスがありません。');
  return loopback;
}

const children = [];
let stopping = false;

function stop(code) {
  if (stopping) return;
  stopping = true;
  process.exitCode = code;
  for (const child of children) {
    if (child.exitCode === null && child.signalCode === null) child.kill();
  }
}

function launch(label, executable, args, options = {}) {
  const child = spawn(executable, args, { cwd: app, stdio: 'inherit', ...options });
  children.push(child);
  child.on('error', error => {
    console.error(label + 'を起動できませんでした。' + error.message);
    stop(1);
  });
  child.on('exit', code => {
    if (!stopping) console.error(label + 'が終了しました。');
    stop(code || 1);
  });
  return child;
}

let frontend;
try {
  frontend = frontendNetwork();
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}

if (frontend && !existsSync(join(ragRoot, 'app_server.py'))) {
  console.error('Togashi-LLMのapp_server.pyが見つかりません。RAG_ROOTを確認してください。');
  process.exitCode = 1;
} else if (frontend) {
  process.on('SIGINT', () => stop(0));
  process.on('SIGTERM', () => stop(0));

  // 検証用の資料設定は同じサーバーで読み込む。通常のチャットには影響しない。
  const sourceScope = join(app, '..', 'docs', 'verification', 'source-scope.json');
  const verificationArgs = !process.argv.includes('--no-verification') && existsSync(sourceScope)
    ? ['--verification-sources', sourceScope]
    : [];

  // CRA serves the frontend from memory. The Python process only needs its API here.
  const server = launch('チャットサーバー', python, [
    '-B', '-X', 'utf8', join(app, 'server', 'lan_server.py'),
    '--project-root', ragRoot, '--frontend-dir', join(app, 'public'), '--port', '0',
    ...verificationArgs,
  ], { stdio: ['ignore', 'pipe', 'inherit'] });

  const lines = createInterface({ input: server.stdout });
  lines.on('line', line => {
    const backend = line.match(/http:\/\/127\.0\.0\.1:\d+(?=\/\s*$)/);
    if (!backend) {
      console.log(line);
      return;
    }
    if (stopping || children.length > 1) return;
    console.log(frontend.name
      ? '接続先 ' + frontend.name + '（' + frontend.address + '）。PCとスマホでこのあと表示されるURLを開いてください。'
      : 'このPC用の開発サーバーを起動します。');
    launch('フロントエンド', process.execPath, [require.resolve('react-scripts/scripts/start')], {
      env: {
        ...process.env,
        HOST: frontend.address,
        TOGASHI_DEV_SUBNET: frontend.cidr,
        HTTPS: 'false',
        BROWSER: process.env.BROWSER || 'none',
        TOGASHI_DEV_BACKEND: backend[0],
      },
    });
  });
}
