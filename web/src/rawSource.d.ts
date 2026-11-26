// Source text imports (`?raw`) for wiring tests. Only tests use them; the app bundle never imports these files.
declare module "*?raw" {
  const content: string;
  export default content;
}
