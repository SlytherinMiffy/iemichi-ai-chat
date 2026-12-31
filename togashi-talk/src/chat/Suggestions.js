import Furigana from '../shared/Furigana';

// resting は、返事を待つ間など、場所だけ残して隠しておくとき true。
export default function Suggestions({ questions, disabled, resting, onAsk }) {
  return (
    <div className="suggestion-list" role="group" aria-label="質問の例" data-resting={resting || undefined}>
      {questions.map((question) => (
        <button type="button" key={question} disabled={disabled} onClick={() => onAsk(question)}><Furigana>{question}</Furigana></button>
      ))}
    </div>
  );
}
