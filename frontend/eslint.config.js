import js from "@eslint/js";
import hooks from "eslint-plugin-react-hooks";
import ts from "typescript-eslint";

export default ts.config(
  { ignores: ["dist", "src/lib/api-types.ts", "test-results", "playwright-report"] },
  js.configs.recommended,
  ...ts.configs.strict,
  hooks.configs.flat.recommended,
);
