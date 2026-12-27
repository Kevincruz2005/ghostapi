/** Three things a visitor cannot see while a page prints. */
export function How() {
  return (
    <section className="how" aria-label="How it works">
      <article className="how-words">
        <h2>Every word is accounted for</h2>
        <p>
          Each word on the page is part of the form or a value that prints back to the same characters. One word left
          over, and nothing is filed.
        </p>
        <p className="how-paper" aria-hidden="true">
          <span>Patient</span> <b>Asha Menon</b> <span>Total</span> <b>198.00</b> <mark>COPY</mark>
        </p>
      </article>
      <article className="how-sums">
        <h2>It finds the sums by itself</h2>
        <p>Nobody says that net plus tax is the total. It tries, keeps what always holds, and stops what breaks it.</p>
        <p className="how-paper" aria-hidden="true">
          <b>180.00</b> + <b>18.00</b> = <b>198.00</b>
        </p>
      </article>
      <article className="how-rule">
        <h2>Decide once</h2>
        <p>Your decision about a remark becomes a rule for every remark that means the same, however it is worded.</p>
        <p className="how-paper" aria-hidden="true">
          <s>Free under guarantee</s> <s>Covered by warranty</s>
        </p>
      </article>
    </section>
  );
}
