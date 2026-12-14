"use client";
import * as React from "react";
import { Accordion as P } from "radix-ui";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

const Accordion = P.Root;
function AccordionItem({ className, ...props }: React.ComponentProps<typeof P.Item>) { return <P.Item className={cn("border-b last:border-b-0", className)} {...props} />; }
function AccordionTrigger({ className, children, ...props }: React.ComponentProps<typeof P.Trigger>) {
  return <P.Header className="flex"><P.Trigger className={cn("flex flex-1 items-center justify-between gap-4 py-3 text-left text-sm font-medium hover:underline [&[data-state=open]>svg]:rotate-180", className)} {...props}>{children}<ChevronDown className="text-muted-foreground size-4 shrink-0 transition-transform" /></P.Trigger></P.Header>;
}
function AccordionContent({ className, children, ...props }: React.ComponentProps<typeof P.Content>) {
  return <P.Content className="overflow-hidden text-sm" {...props}><div className={cn("pt-0 pb-4", className)}>{children}</div></P.Content>;
}
export { Accordion, AccordionItem, AccordionTrigger, AccordionContent };
