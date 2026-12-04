import Editor from "@monaco-editor/react";

export default function CodeEditor({ value, onChange }) {
  return (
    <div className="overflow-hidden rounded border">
      <Editor
        height="360px"
        language="python"
        theme="vs-dark"
        value={value}
        onChange={(next) => onChange(next ?? "")}
        loading={<p className="p-4 text-sm text-gray-400">Loading editor…</p>}
        options={{
          minimap: { enabled: false },
          fontSize: 14,
          tabSize: 4,
          insertSpaces: true,
          scrollBeyondLastLine: false,
          automaticLayout: true,
          wordWrap: "on",
        }}
      />
    </div>
  );
}