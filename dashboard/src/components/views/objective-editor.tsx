"use client";
import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import type { Draft, Field, ObjectivesView, TestSpec } from "@/lib/objectives";

const ANY = "__any";

/** Write an objective in plain words, then say what would show it's true. The fields come from the server's list of test types. */
export function ObjectiveEditor({ start, view, busy, onSave, onClose, onDelete }: {
  start: Draft; view: ObjectivesView; busy: boolean; onSave: (d: Draft) => void; onClose: () => void; onDelete?: () => void;
}) {
  const [d, setD] = useState<Draft>(start);
  const setTest = (i: number, t: TestSpec) => setD({ ...d, tests: d.tests.map((x, j) => (j === i ? t : x)) });
  const blank = (type: string): TestSpec => {
    const spec = view.types.find((t) => t.type === type)!;
    return { type, ...Object.fromEntries(spec.fields.filter((f) => f.default !== undefined).map((f) => [f.key, f.default])) };
  };
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="overflow-y-auto">
        <SheetHeader>
          <SheetTitle>{start.id ? "Edit objective" : "New objective"}</SheetTitle>
          <SheetDescription>Say what should be true, then add the tests that would show it.</SheetDescription>
        </SheetHeader>
        <form className="flex flex-1 flex-col gap-5 px-4 pb-4" onSubmit={(e) => { e.preventDefault(); onSave(d); }}>
          <div className="flex flex-col gap-2">
            <Label htmlFor="o-name">Objective</Label>
            <Input id="o-name" required autoFocus maxLength={200} value={d.name} placeholder="Funders can see who we've worked with" onChange={(e) => setD({ ...d, name: e.target.value })} />
          </div>
          <div className="flex flex-col gap-2">
            <Label id="o-area">Where it should happen</Label>
            <Select value={d.area} onValueChange={(v) => setD({ ...d, area: v as Draft["area"] })}>
              <SelectTrigger aria-labelledby="o-area" className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>{Object.entries(view.areas).map(([k, l]) => <SelectItem key={k} value={k}>{l}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          {d.tests.map((t, i) => {
            const spec = view.types.find((x) => x.type === t.type)!;
            return (
              <fieldset key={i} className="flex flex-col gap-3 rounded-lg border p-3">
                <legend className="px-1 text-xs font-medium">Test {i + 1}</legend>
                <div className="flex gap-2">
                  <Select value={t.type} onValueChange={(v) => setTest(i, blank(v))}>
                    <SelectTrigger aria-label={`Test ${i + 1}: what to test`} className="w-full"><SelectValue /></SelectTrigger>
                    <SelectContent>{view.types.map((x) => <SelectItem key={x.type} value={x.type}>{x.label}</SelectItem>)}</SelectContent>
                  </Select>
                  <Button type="button" size="icon" variant="ghost" aria-label={`Remove test ${i + 1}`} onClick={() => setD({ ...d, tests: d.tests.filter((_, j) => j !== i) })}><Trash2 /></Button>
                </div>
                {spec.fields.map((f) => <TestField key={`${t.type}-${f.key}`} id={`t${i}-${f.key}`} f={f} view={view} value={t[f.key]} onChange={(v) => setTest(i, { ...t, [f.key]: v })} />)}
              </fieldset>
            );
          })}
          <Button type="button" variant="outline" className="self-start"
            onClick={() => setD({ ...d, tests: [...d.tests, blank(d.area === "web" ? "mentioned" : "task")] })}><Plus /> Add a test</Button>
          <div className="mt-auto flex items-center gap-2 border-t pt-4">
            <Button type="submit" disabled={busy}>Save</Button>
            <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
            {onDelete && <Button type="button" variant="ghost" className="ml-auto" disabled={busy} onClick={onDelete}><Trash2 /> Delete</Button>}
          </div>
        </form>
      </SheetContent>
    </Sheet>
  );
}

function TestField({ id, f, view, value, onChange }: { id: string; f: Field; view: ObjectivesView; value: unknown; onChange: (v: unknown) => void }) {
  if (f.kind === "bool") {
    return <label className="flex items-center gap-2 text-sm"><Checkbox checked={!!value} onCheckedChange={(v) => onChange(v === true)} />{f.label}</label>;
  }
  const choices = f.kind === "select" ? f.options! : f.kind === "tag" || f.kind === "prompt" || f.kind === "competitor"
    ? view.options[f.kind].map((x) => ({ value: x, label: x })) : null;
  const known = !value || choices?.some((c) => c.value === value);
  if (choices) {
    if (!choices.length && !f.required) return null;
    return (
      <div className="flex min-w-0 flex-col gap-1.5">
        <Label id={id} className="text-xs">{f.label}</Label>
        {!choices.length ? <p className="text-muted-foreground text-xs">Add a competitor in Brands &amp; prompts first.</p> : (
          <Select value={value ? String(value) : f.required ? undefined : ANY} onValueChange={(v) => onChange(v === ANY ? undefined : v)}>
            <SelectTrigger aria-labelledby={id} className="w-full min-w-0 [&>span]:truncate"><SelectValue placeholder="Choose" /></SelectTrigger>
            <SelectContent>
              {!f.required && <SelectItem value={ANY}>All questions</SelectItem>}
              {!known && <SelectItem value={String(value)}>{String(value)}</SelectItem>}
              {choices.map((c) => <SelectItem key={c.value} value={c.value}>{c.label}</SelectItem>)}
            </SelectContent>
          </Select>
        )}
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id} className="text-xs">{f.label}</Label>
      <Input id={id} required={f.required} type={f.kind === "number" ? "number" : f.kind === "url" ? "url" : "text"} min={f.min} max={f.max} step="any"
        list={f.kind === "task" ? `${id}-list` : undefined} placeholder={f.kind === "url" ? "https://" : undefined}
        value={Array.isArray(value) ? value.join(", ") : value === undefined || value === null ? "" : String(value)} onChange={(e) => onChange(e.target.value)} />
      {f.kind === "task" && <datalist id={`${id}-list`}>{view.options.task.map((x) => <option key={x} value={x} />)}</datalist>}
      {f.hint && <p className="text-muted-foreground text-xs">{f.hint}</p>}
    </div>
  );
}
