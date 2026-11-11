/**
 * Customer-resolution panel state (Requirement 10.23): "remember this
 * spelling" starts unchecked and is unchecked again after every request,
 * whether it succeeded or failed.
 */
export interface CustomerPanelState {
  saveAlias: boolean;
  pending: boolean;
}

export type CustomerPanelAction =
  | { type: "set_save_alias"; value: boolean }
  | { type: "request_started" }
  | { type: "request_finished" };

export const initialCustomerPanelState: CustomerPanelState = { saveAlias: false, pending: false };

export function customerPanelReducer(state: CustomerPanelState, action: CustomerPanelAction): CustomerPanelState {
  switch (action.type) {
    case "set_save_alias":
      return state.pending ? state : { ...state, saveAlias: action.value };
    case "request_started":
      return { ...state, pending: true };
    case "request_finished":
      return { saveAlias: false, pending: false };
  }
}
