import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import BarList from "./BarList";
import ColumnChart, { niceMax } from "./ColumnChart";
import Pagination from "./Pagination";

test("Pagination moves one page at a time and stops at the ends", async () => {
  const onChange = vi.fn();
  const { rerender } = render(<Pagination page={1} pages={3} onChange={onChange} />);
  expect(screen.getByText("Page 1 of 3")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(onChange).toHaveBeenCalledWith(2);

  rerender(<Pagination page={3} pages={3} onChange={onChange} />);
  expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "Previous" }));
  expect(onChange).toHaveBeenLastCalledWith(2);
});

test("Pagination is hidden when there is only one page", () => {
  const { container } = render(<Pagination page={1} pages={1} onChange={() => {}} />);
  expect(container).toBeEmptyDOMElement();
});

test("BarList prints each value with its share and scales bars to the longest", () => {
  render(<BarList title="Why" total={200} rows={[{ label: "Listeria", value: 100 }, { label: "Glass", value: 25 }]} />);
  const rows = screen.getAllByRole("listitem");
  expect(rows).toHaveLength(2);
  expect(within(rows[0]).getByText("50.0%")).toBeInTheDocument();
  expect(within(rows[1]).getByText("12.5%")).toBeInTheDocument();
  expect(rows[0].querySelector(".bar-fill")).toHaveStyle({ width: "100%" });
  expect(rows[1].querySelector(".bar-fill")).toHaveStyle({ width: "25%" });
});

test("niceMax rounds up to a clean axis value", () => {
  expect(niceMax(3203)).toBe(4000);
  expect(niceMax(46)).toBe(50);
  expect(niceMax(1000)).toBe(1000);
  expect(niceMax(0)).toBe(1);
});

test("ColumnChart draws one labelled column per year and shows a tooltip on hover", async () => {
  const rows = [{ label: "2024", value: 1409 }, { label: "2025", value: 1617 }, { label: "2026", value: 1261 }];
  render(<ColumnChart title="Recalls per year" unit="recalled products" rows={rows} />);
  expect(screen.getAllByRole("img")).toHaveLength(3);
  const column = screen.getByRole("img", { name: "2025: 1,617 recalled products" });
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  await userEvent.hover(column);
  expect(screen.getByRole("status")).toHaveTextContent("1,617 recalled products in 2025");
  await userEvent.unhover(column);
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  // The same numbers are available without hovering, as a table.
  expect(screen.getByRole("table")).toHaveTextContent("20241,409");
});
