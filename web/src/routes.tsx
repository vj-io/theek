import type { ComponentType } from "react";
import { ControlPage } from "./Control";
import { DockPage } from "./Dock";
import { MapPage } from "./MapPage";
import { PartnerPage } from "./Phone";
import { ResultsPage } from "./ResultsPage";
import { StagePage } from "./Stage";
import { StartPage } from "./Start";
import { TechnicianPage } from "./TechnicianPage";

export const ROUTES: Record<string, ComponentType<{ args: string[] }>> = {
  "": StartPage,
  stage: StagePage,
  partner: PartnerPage,
  map: MapPage,
  control: ControlPage,
  dock: DockPage,
  technician: TechnicianPage,
  results: ResultsPage,
};
