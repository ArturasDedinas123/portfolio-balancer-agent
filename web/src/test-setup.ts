import "@testing-library/jest-dom/vitest";

// jsdom implements no layout, so `scrollIntoView` simply does not exist on its elements.
// Real browsers have it. Stubbed here rather than guarded in the component, because the
// component is correct and the gap belongs to the environment — adding a defensive check in
// application code to satisfy a test double is how test doubles start shaping the design.
Element.prototype.scrollIntoView = () => {};
