"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/field";

/**
 * In-page replacements for window.confirm / window.prompt.
 *
 *   const { confirm, prompt } = useConfirm();
 *   if (!(await confirm({ title: "Delete this draft?", tone: "danger" }))) return;
 *   const reason = await prompt({ title: "Reject payment", label: "Reason", minLength: 3 });
 *
 * Uses the native <dialog> element, so focus stays inside it and Esc cancels.
 */

interface BaseOptions {
  title: string;
  message?: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "primary" | "danger";
}

interface PromptOptions extends BaseOptions {
  label: string;
  placeholder?: string;
  defaultValue?: string;
  minLength?: number;
  required?: boolean;
  multiline?: boolean;
}

type Request =
  | { kind: "confirm"; options: BaseOptions; resolve: (value: boolean) => void }
  | { kind: "prompt"; options: PromptOptions; resolve: (value: string | null) => void };

interface ConfirmApi {
  confirm: (options: BaseOptions) => Promise<boolean>;
  prompt: (options: PromptOptions) => Promise<string | null>;
}

const ConfirmContext = createContext<ConfirmApi | null>(null);

export function useConfirm(): ConfirmApi {
  const api = useContext(ConfirmContext);
  if (!api) throw new Error("useConfirm must be used inside <ConfirmProvider>");
  return api;
}

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [request, setRequest] = useState<Request | null>(null);
  const [value, setValue] = useState("");
  const dialogRef = useRef<HTMLDialogElement>(null);

  const confirm = useCallback(
    (options: BaseOptions) =>
      new Promise<boolean>((resolve) => {
        setRequest({ kind: "confirm", options, resolve });
      }),
    [],
  );
  const prompt = useCallback(
    (options: PromptOptions) =>
      new Promise<string | null>((resolve) => {
        setValue(options.defaultValue ?? "");
        setRequest({ kind: "prompt", options, resolve });
      }),
    [],
  );

  useEffect(() => {
    const dialog = dialogRef.current;
    if (request && dialog && !dialog.open) dialog.showModal();
  }, [request]);

  function finish(accepted: boolean) {
    if (!request) return;
    if (request.kind === "confirm") request.resolve(accepted);
    else request.resolve(accepted ? value.trim() : null);
    dialogRef.current?.close();
    setRequest(null);
  }

  const options = request?.options;
  const minLength = request?.kind === "prompt" ? (request.options.minLength ?? (request.options.required === false ? 0 : 1)) : 0;
  const invalid = request?.kind === "prompt" && value.trim().length < minLength;

  return (
    <ConfirmContext.Provider value={{ confirm, prompt }}>
      {children}
      <dialog
        ref={dialogRef}
        onCancel={(e) => {
          e.preventDefault();
          finish(false);
        }}
        className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-card border border-border bg-surface p-0 text-fg shadow-2xl backdrop:bg-navy-950/50 backdrop:backdrop-blur-[2px]"
        aria-labelledby="confirm-title"
      >
        {options && (
          <form
            method="dialog"
            className="space-y-4 p-6"
            onSubmit={(e) => {
              e.preventDefault();
              if (!invalid) finish(true);
            }}
          >
            <h2 id="confirm-title" className="text-lg font-semibold">
              {options.title}
            </h2>
            {options.message && <div className="text-sm text-fg-muted">{options.message}</div>}
            {request?.kind === "prompt" && (
              <Field
                label={request.options.label}
                htmlFor="confirm-input"
                hint={minLength > 1 ? `At least ${minLength} characters.` : undefined}
              >
                {request.options.multiline ? (
                  <Textarea
                    id="confirm-input"
                    autoFocus
                    rows={3}
                    value={value}
                    placeholder={request.options.placeholder}
                    onChange={(e) => setValue(e.target.value)}
                  />
                ) : (
                  <Input
                    id="confirm-input"
                    autoFocus
                    value={value}
                    placeholder={request.options.placeholder}
                    onChange={(e) => setValue(e.target.value)}
                  />
                )}
              </Field>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="secondary" onClick={() => finish(false)}>
                {options.cancelLabel ?? "Cancel"}
              </Button>
              <Button
                type="submit"
                variant={options.tone === "danger" ? "danger" : "primary"}
                disabled={invalid}
                autoFocus={request?.kind === "confirm"}
              >
                {options.confirmLabel ?? "Confirm"}
              </Button>
            </div>
          </form>
        )}
      </dialog>
    </ConfirmContext.Provider>
  );
}
