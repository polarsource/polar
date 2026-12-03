import path from "node:path";
import ts from "typescript";
import { expect, test } from "vitest";

const sourceDirectory = path.resolve(import.meta.dirname, "..");

// Augmenting Register types every client in the program, so the check runs in a program of its own.
const typeErrors = (source: string): string[] => {
  const configPath = path.resolve(sourceDirectory, "../tsconfig.json");
  const { config } = ts.readConfigFile(configPath, ts.sys.readFile);
  const { options } = ts.parseJsonConfigFileContent(config, ts.sys, path.dirname(configPath));
  const fixturePath = path.join(sourceDirectory, "register.fixture.ts");
  const host = ts.createCompilerHost(options);
  const getSourceFile = host.getSourceFile.bind(host);
  host.getSourceFile = (fileName, languageVersion, ...rest) =>
    path.resolve(fileName) === fixturePath
      ? ts.createSourceFile(fileName, source, languageVersion)
      : getSourceFile(fileName, languageVersion, ...rest);
  const fileExists = host.fileExists.bind(host);
  host.fileExists = (fileName) => path.resolve(fileName) === fixturePath || fileExists(fileName);
  const program = ts.createProgram([fixturePath], options, host);
  return ts
    .getPreEmitDiagnostics(program, program.getSourceFile(fixturePath))
    .map((diagnostic) => {
      const line = diagnostic.file?.getLineAndCharacterOfPosition(diagnostic.start ?? 0).line;
      return `${line}: ${ts.flattenDiagnosticMessageText(diagnostic.messageText, "\n")}`;
    });
};

test("registered resources type a client without a config", () => {
  const errors = typeErrors(`
import { createPolar } from "./{{ ir.versions[-1].version }}/client";

declare module "./resources" {
  interface Register {
    resources: {
      products: "pro";
      meters: "tool_call";
      customFields: string;
      benefits: { custom_servers: { max: number } };
      events: { signup: undefined };
    };
  }
}

const actor = createPolar({ accessToken: "token" }).actor({ external_customer_id: "alice" });
void actor.track({ name: "signup" });
void actor.track({ name: "typo" });
void actor.balance("tool_call");
void actor.balance("typo");
`);
  expect(errors.map((error) => error.split(":")[0])).toEqual(["17", "19"]);
}, 60_000);
