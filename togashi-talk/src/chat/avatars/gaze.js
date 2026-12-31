import { Group, MathUtils, Vector3 } from 'three';

const { clamp, degToRad, euclideanModulo, smoothstep } = MathUtils;

const EYES = 14; // 目だけで見られる角度（度）
const HEAD = { yaw: 48, pitch: 24 }; // 首を回せる角度（度）

// 3D版の体を回しても、顔と目はこちらを見続けるようにする。後ろに回ると、あきらめて前を向く。
export function createGaze(model) {
  const head = model.getObjectByName('HeadGroup');
  const irises = ['IrisL', 'IrisR'].map(name => model.getObjectByName(name));
  // 頭の動きは動作データが書き換えるので、外側に足した関節を首の付け根で回す。
  const joint = head.position.clone();
  const offset = new Vector3();
  const neck = new Group();
  head.parent.add(neck);
  neck.add(head);
  let eyes = null;

  return {
    // 動作データは変わった値しか書き直さない。足した分が残らないように、動作を進める前に元へ戻す。
    release() {
      if (eyes) irises.forEach(({ morphTargetInfluences: shape }, i) => shape.splice(0, shape.length, ...eyes[i]));
      eyes = null;
    },
    // yaw と pitch は、体の向き（度）。
    look(yaw, pitch) {
      const side = euclideanModulo(yaw + 180, 360) - 180;
      const interest = 1 - smoothstep(Math.abs(side), 95, 150);
      const across = -side * interest;
      const up = pitch * interest;
      const eyeX = clamp(across * 0.3, -EYES, EYES);
      const eyeY = clamp(up * 0.3, -EYES / 2, EYES / 2);
      neck.rotation.set(
        degToRad(-clamp(up - eyeY, -HEAD.pitch, HEAD.pitch)), degToRad(clamp(across - eyeX, -HEAD.yaw, HEAD.yaw)), 0, 'YXZ');
      neck.position.copy(joint).sub(offset.copy(joint).applyQuaternion(neck.quaternion));
      eyes = irises.map(({ morphTargetInfluences }) => morphTargetInfluences.slice());
      for (const { morphTargetInfluences: shape, morphTargetDictionary: index } of irises) {
        shape[index.lookLeft] += Math.max(0, eyeX) / EYES;
        shape[index.lookRight] += Math.max(0, -eyeX) / EYES;
        shape[index.lookUp] += Math.max(0, eyeY) / EYES;
        shape[index.lookDown] += Math.max(0, -eyeY) / EYES;
      }
    },
  };
}
