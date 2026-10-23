import { useState } from "react";
export type FontOption = { family: string; bundled: boolean };
export function FontSelect({
  label,
  value,
  fonts,
  onChange,
}: {
  label: string;
  value: string;
  fonts: FontOption[];
  onChange: (font: string) => void;
}) {
  const [filter, setFilter] = useState("");
  const visible = fonts.filter(
    (f) =>
      f.family === value ||
      f.family.toLowerCase().includes(filter.toLowerCase()),
  );
  return (
    <div className="font-picker">
      <label>
        {label}
        <input
          aria-label={`${label} 검색`}
          placeholder="글꼴 이름으로 검색"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      </label>
      <select
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {!fonts.some((f) => f.family === value) && (
          <option value={value}>{value}</option>
        )}
        {visible.map((f) => (
          <option key={f.family} value={f.family}>
            {f.family}
            {f.bundled ? " · 앱 기본" : ""}
          </option>
        ))}
      </select>
      <p
        className="font-preview"
        style={{ fontFamily: `"${value}", sans-serif` }}
      >
        내 이야기를, 내 방식으로. <span>Aa 123</span>
      </p>
    </div>
  );
}
