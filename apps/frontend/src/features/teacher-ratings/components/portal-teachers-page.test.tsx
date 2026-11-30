import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import type { TeacherRatingTeacher } from "../schemas";
import { TeacherCard } from "./portal-teachers-page";

const API = env.NEXT_PUBLIC_API_URL;

const TEACHER: TeacherRatingTeacher = {
  staff_id: 5,
  full_name: "Tara Singh",
  designation: "Teacher",
  is_class_teacher: true,
  subjects: ["Maths"],
  my_rating: null,
};

describe("TeacherCard", () => {
  it("requires a star rating, then posts it", async () => {
    const sent = vi.fn();
    server.use(
      http.post(`${API}/portal/students/9/teacher-ratings`, async ({ request }) => {
        sent(await request.json());
        return HttpResponse.json(
          { id: 1, rating: 4, comment: "Kind", status: "pending", created_at: "2026-10-01" },
          { status: 201 },
        );
      }),
    );
    renderWithProviders(<TeacherCard teacher={TEACHER} studentId={9} />);
    expect(screen.getByText("Class teacher")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Submit rating" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose 1 to 5 stars.");
    expect(sent).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("radio", { name: "4 stars out of 5" }));
    await userEvent.type(screen.getByLabelText("Comment (optional)"), "Kind");
    await userEvent.click(screen.getByRole("button", { name: "Submit rating" }));
    await vi.waitFor(() =>
      expect(sent).toHaveBeenCalledWith({ staff_id: 5, rating: 4, comment: "Kind" }),
    );
  });

  it("shows my rating instead of the form once rated", () => {
    renderWithProviders(
      <TeacherCard
        teacher={{
          ...TEACHER,
          my_rating: { id: 3, rating: 5, comment: null, status: "approved", created_at: "x" },
        }}
        studentId={9}
      />,
    );
    expect(screen.getByRole("img", { name: "5 stars out of 5" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Submit rating" })).not.toBeInTheDocument();
  });
});
