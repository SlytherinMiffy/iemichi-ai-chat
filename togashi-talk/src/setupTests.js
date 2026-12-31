// 表示や操作の状態を確かめる書き方（toBeVisible など）を足す。
import '@testing-library/jest-dom';

// jsdomにも、ローカルブラウザと同じ暗号乱数APIを用意する。
Object.defineProperty(window, 'crypto', { value: require('crypto').webcrypto, configurable: true });

// jsdomにないので、押したボタンの番号が分かるマウスのイベントで代える。
window.PointerEvent = class PointerEvent extends MouseEvent {};

// jsdomの<dialog>は開閉できないので、画面で使う分だけまねる。
const openers = new WeakMap();
Object.assign(HTMLDialogElement.prototype, {
  showModal() {
    openers.set(this, document.activeElement);
    this.setAttribute('open', '');
    this.querySelector('button, input, select, a[href]')?.focus();
  },
  close() {
    if (!this.hasAttribute('open')) return;
    this.removeAttribute('open');
    openers.get(this)?.focus();
    this.dispatchEvent(new Event('close'));
  }
});
document.addEventListener('keydown', ({ key, target }) => { if (key === 'Escape') target.closest?.('dialog[open]')?.close(); });
