import { useState } from "react";
import { Field } from "../../components/form";

/** For a code from the app. With `recovery`, a button switches to the longer recovery codes. */
export function CodeField({
  label,
  value,
  onChange,
  recovery = false,
}: {
  label: string;
  value: string;
  onChange: (code: string) => void;
  recovery?: boolean;
}) {
  const [long, setLong] = useState(false);
  return (
    <div>
      <Field
        key={String(long)}
        label={long ? "Recovery code" : label}
        // Phones show the right keyboard, and some fill the code in.
        inputMode={long ? "text" : "numeric"}
        autoComplete={long ? "off" : "one-time-code"}
        autoFocus
        required
        maxLength={long ? 40 : 10}
        spellCheck={false}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      {recovery && (
        <button
          type="button"
          onClick={() => {
            setLong(!long);
            onChange("");
          }}
          className="mt-2 min-h-11 text-sm underline underline-offset-4"
        >
          {long ? "Use the app instead" : "Lost your phone? Use a recovery code"}
        </button>
      )}
    </div>
  );
}
