// What the workspace panels work with: the plan, the model on screen, the design and its history, where the user is
// (storey, room, selected object), and the edits that need checking (furniture placement, plan geometry).

import type { BuildingPlan, EditCommand, RoomGeometry, Unit } from "../../../lib/types";
import type { DesignState } from "../design/useDesign";
import type { AddedFurniture, FurnitureEdit } from "../design/document";
import type { SceneSelection } from "../identity";
import type { BuiltModel } from "../model";

export interface Workspace {
  plan: BuildingPlan;
  /** the plan version on screen */
  version: number;
  unit: Unit;
  /** the generated model (no cut), and the same with the design's furniture */
  base: BuiltModel;
  model: BuiltModel;
  design: DesignState;
  /** the physical storey in focus and its plan level */
  storey: number;
  level: number;
  /** the selected room on the floor in focus */
  room: RoomGeometry | null;
  selection: SceneSelection | null;
  select: (sel: SceneSelection | null) => void;
  selectRoom: (roomId: string | null) => void;
  notify: (message: string, tone?: "ok" | "bad") => void;
  /** a furniture change, checked first (placement in the room, clear of walls, other pieces, door swings) */
  furnish: (scope: string, item: string, edit: FurnitureEdit | null, label: string) => boolean;
  /** a new piece in a room, placed at the first free spot from where it is asked for */
  addPiece: (piece: AddedFurniture, label: string) => boolean;
  /** a change of the plan's geometry (a typed edit command): validated by the server, a new plan version when accepted */
  editPlan?: (command: EditCommand, label: string) => Promise<boolean>;
  /** a geometry edit is on its way to the server */
  planBusy: boolean;
  /** demo mode: no server, geometry edits are not available */
  readOnlyPlan: boolean;
}
