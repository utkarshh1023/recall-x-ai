# React state management notes

Keep server state and client state apart. TanStack Query caches server data, retries failed requests and refetches when the window regains focus. Local interface state belongs in useState or useReducer. Context is fine for the theme and the signed-in user, but a large context value re-renders every consumer. Redux Toolkit is worth it only when many distant components edit the same client state.
