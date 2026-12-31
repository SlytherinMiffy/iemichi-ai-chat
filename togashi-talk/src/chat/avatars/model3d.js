import {
  DataTexture, DirectionalLight, DoubleSide, EquirectangularReflectionMapping, HemisphereLight,
  MathUtils, MeshBasicMaterial, OrthographicCamera, PMREMGenerator, Scene, WebGLRenderer,
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { Conversation } from './conversation';
import { bodyFrame } from './framing';
import { createGaze } from './gaze';
import PackedModel from './packedModel';

const HEIGHT = 1.796; // モデルの頭頂の高さ（m）。足元は0。
// 正面を向いているときに、家通を見る角度（ラジアン）。少し斜めから、わずかに見下ろす。
const TURN = -9 * Math.PI / 180;
const TILT = 0.03;

let modelData; // 画面を行き来しても読み直さない。

export function preload() {
  modelData ??= load().catch(error => { modelData = undefined; throw error; });
  return modelData;
}

async function load() {
  const response = await fetch('/avatars/3d/Iemichi-chat.glb');
  if (!response.ok) throw new Error('3D版のモデルを読み込めませんでした。');
  const file = await response.arrayBuffer();
  // 別スレッドを使えない端末では、GLTFLoaderで読むときに PackedModel が元に戻す。
  return { file, views: await unpackInBackground(file).catch(() => undefined) };
}

// 詰めたデータを、画面とは別のスレッドで元に戻す。画面の側で戻すと、遅い端末では0.3秒ほど操作を受け付けない。
function unpackInBackground(file) {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL('./unpack.worker.js', import.meta.url));
    worker.onmessage = ({ data }) => { worker.terminate(); resolve(data); };
    worker.onerror = error => { worker.terminate(); reject(error); };
    worker.postMessage(file);
  });
}

// 準備の途中で区切り、入力や描画を先に済ませられるようにする。
const pause = () => new Promise(resolve => {
  const { port1, port2 } = new MessageChannel();
  port1.onmessage = () => { port1.close(); resolve(); };
  port2.postMessage(null);
});

// 鎧と髪の映り込み。制作時の確認画面（Iemichi-motion-3d.html）と同じ計算。
async function reflection(renderer) {
  const generator = new PMREMGenerator(renderer);
  generator.compileEquirectangularShader(); // 描画装置の準備は裏で進む。その間に元の絵を計算する。
  await pause();
  const width = 256;
  const height = 128;
  const data = new Uint8Array(width * height * 4);
  const windows = Array.from({ length: width }, (_, x) => {
    const angle = x / width * Math.PI * 2;
    return Math.max(0, Math.cos(4 * angle - 0.7)) ** 9 + 0.36 * Math.cos(7 * angle + 1.5) ** 14;
  });
  for (let y = 0; y < height; y++) {
    const v = y / height;
    const horizon = 0.3 * Math.exp(-(((v - 0.47) * 10) ** 2));
    for (let x = 0; x < width; x++) {
      const light = 0.072 + 0.3 * v + 0.58 * windows[x] + horizon;
      const i = (y * width + x) * 4;
      data[i] = Math.min(255, 248 * light);
      data[i + 1] = Math.min(255, 247 * light);
      data[i + 2] = Math.min(255, 255 * light);
      data[i + 3] = 255;
    }
  }
  const texture = new DataTexture(data, width, height);
  texture.mapping = EquirectangularReflectionMapping;
  texture.needsUpdate = true;
  await pause();
  const environment = generator.fromEquirectangular(texture);
  generator.dispose();
  texture.dispose();
  return environment;
}

function addLight(scene, color, intensity, ...position) {
  const light = new DirectionalLight(color, intensity);
  light.position.set(...position);
  scene.add(light);
}

export async function create(canvas, { still }) {
  const loading = preload();
  loading.catch(() => {}); // 失敗は、下の await で知らせる。
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true });
  try {
    await pause();
    const environment = await reflection(renderer); // モデルを受け取っている間に済ませる。
    const { file, views } = await loading;
    const gltf = await new GLTFLoader().register(parser => new PackedModel(parser, views)).parseAsync(file, '');
    return await prepare(gltf, renderer, environment, still);
  } catch (error) {
    renderer.dispose();
    renderer.forceContextLoss();
    throw error;
  }
}

async function prepare(gltf, renderer, environment, still) {
  const canvas = renderer.domElement;
  const scene = new Scene();
  const camera = new OrthographicCamera(-1, 1, 1, -1, 0.1, 14);
  scene.add(gltf.scene);
  scene.add(new HemisphereLight(16775935, 16769772, 1.63));
  addLight(scene, 16773861, 1.81, -3, 4, 4);
  addLight(scene, 13164543, 0.6, 4, 1, 2);
  addLight(scene, 12443647, 2.15, 1.5, 2, -3);
  scene.environment = environment.texture;
  scene.environmentIntensity = 0.43;
  const meshes = [];
  gltf.scene.traverse(object => {
    if (!object.isMesh) return;
    meshes.push(object);
    if (object.material.name === 'Ink') object.material = new MeshBasicMaterial({ side: DoubleSide, vertexColors: true });
    else if (object.material.name === 'Kintsugi') object.material.envMapIntensity = 1.18;
  });

  // 質感の計算の準備と、頂点や画像を描画装置へ送る作業は、部品を数個ずつに分ける。まとめて行うと、その間は画面が止まる。
  const groups = [];
  for (let i = 0; i < meshes.length; i += 6) groups.push(meshes.slice(i, i + 6));
  const compiling = [];
  for (const group of groups) {
    for (const mesh of group) compiling.push(renderer.compileAsync(mesh, camera, scene));
    await pause();
  }
  await Promise.all(compiling);
  meshes.forEach(mesh => { mesh.visible = false; mesh.frustumCulled = false; });
  for (const group of groups) {
    group.forEach(mesh => { mesh.visible = true; });
    renderer.render(scene, camera);
    group.forEach(mesh => { mesh.visible = false; });
    await pause();
  }
  meshes.forEach(mesh => { mesh.visible = true; mesh.frustumCulled = true; });

  const motion = new Conversation(gltf, 'idle');
  const gaze = createGaze(gltf.scene);
  let size = '';
  let waving = false;

  function follow(activity, dt) {
    if (activity === 'greeting' && !waving) { waving = true; motion.setState('greeting'); return; }
    if (activity === 'greeting') {
      // 押し続けても1回分で止め、待機に戻す。
      if (motion.state === 'greeting' && motion.time + dt >= motion.duration - 0.7) motion.setState('idle');
      return;
    }
    // 手を振っている途中で字幕が消えても、しぐさは最後まで見せる。
    if (activity === 'idle' && motion.state === 'greeting' && motion.time + dt < motion.duration - 0.7) return;
    waving = false;
    motion.setState(activity);
  }

  function frame(dt, view) {
    if (!still) follow(view.activity, dt);
    motion.setMouthOpen(view.activity === 'speaking' ? view.mouth : null);
    gaze.release();
    motion.update(still ? 0 : dt);
    gaze.look(view.yaw, view.pitch);

    const { clientWidth: width, clientHeight: height } = canvas;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    if (size !== `${width}x${height}@${ratio}`) {
      size = `${width}x${height}@${ratio}`;
      renderer.setPixelRatio(ratio);
      renderer.setSize(width, height, false);
    }
    const { span, headroom } = bodyFrame(width, height, view);
    const tall = span * HEIGHT;
    const wide = tall * width / height;
    const center = HEIGHT + headroom * tall - tall / 2;
    Object.assign(camera, { left: -wide / 2, right: wide / 2, top: tall / 2, bottom: -tall / 2 });
    // 左右は家通を回し、上下は見る高さを変える。明かりは画面に対して動かないので、どちらを向いても顔が暗くならない。
    gltf.scene.rotation.y = MathUtils.degToRad(view.yaw);
    const tilt = TILT + MathUtils.degToRad(view.pitch);
    camera.position.set(
      4 * Math.sin(TURN) * Math.cos(tilt), center + 4 * Math.sin(tilt), 4 * Math.cos(TURN) * Math.cos(tilt));
    camera.lookAt(0, center, 0);
    camera.updateProjectionMatrix();
    renderer.render(scene, camera);
  }

  function dispose() {
    motion.dispose();
    environment.dispose();
    gltf.scene.traverse(object => {
      if (!object.isMesh) return;
      object.geometry.dispose();
      for (const value of Object.values(object.material)) if (value?.isTexture) value.dispose();
      object.material.dispose();
    });
    renderer.dispose();
    renderer.forceContextLoss();
  }

  return { frame, dispose };
}
