import type { ComponentType } from "react";
import { PartnerPage } from "./Phone";
import { StagePage } from "./Stage";

export const ROUTES: Record<string, ComponentType<{ args: string[] }>> = {
  "": StagePage,
  stage: StagePage,
  partner: PartnerPage,
};
