import { useState } from "react";
import { print } from "./api.ts";
import { slug } from "./words.ts";

interface Props {
  agentsOff: string;
  busy: boolean;
  onPrint: (work: () => Promise<{ page: number }>) => Promise<void>;
}

/** What a visitor's own program has printed, as files. */
export function OwnFile({ agentsOff, busy, onPrint }: Props) {
  const [name, setName] = useState("My program");
  const [over, setOver] = useState(false);

  const send = (files: Blob[], program = name) => {
    if (busy || !files.length) return;
    void onPrint(async () => {
      let last = { page: 0 };
      for (const file of files) last = await print(slug(program), file);
      return last;
    });
  };
  const sendOurs = async () => {
    const files = [1, 2, 3].map((n) => fetch(`/samples/shop-${n}.pdf`).then((response) => response.blob()));
    send(await Promise.all(files), "Garment shop");
  };

  return (
    <div className="own fields">
      <label>
        <span>Name of the program</span>
        <input value={name} maxLength={40} onChange={(event) => setName(event.target.value)} />
      </label>
      <label
        className={`drop ${over ? "drop-over" : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(event) => {
          event.preventDefault();
          setOver(false);
          send([...event.dataTransfer.files]);
        }}
      >
        <strong>Choose files, or drop them here</strong>
        <span>PDF, PostScript or plain text, one document in each</span>
        <input
          type="file"
          multiple
          accept=".pdf,.ps,.prn,.txt"
          disabled={busy}
          onChange={(event) => {
            send([...(event.target.files ?? [])]);
            event.target.value = ""; // so that the same file can be sent again
          }}
        />
      </label>
      <p>
        {agentsOff
          ? `Nothing new can be learned now. ${agentsOff}.`
          : "Three documents of the same kind are enough for the agents to learn how to read them."}
      </p>
      <button type="button" disabled={busy || !!agentsOff} onClick={() => void sendOurs()}>
        No files? Take three from a garment shop
      </button>
      <p className="aside">Do not send anything private here. To learn, a language model gets to see the words.</p>
    </div>
  );
}
