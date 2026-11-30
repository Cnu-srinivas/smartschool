/**
 * MSW handlers for transport and hostel (admin + portal). Small in-memory data shaped like the
 * API responses; fee lines are computed from the schedule (all unpaid) to keep the mock simple.
 */
import { http, delay } from "msw";

import type {
  Hostel,
  HostelAllocation,
  HostelRoom,
  HostelRoomType,
} from "@/features/hostel/schemas";
import type {
  TransportAssignment,
  TransportPickupPoint,
  TransportRoute,
  TransportRouteStop,
  TransportVehicle,
} from "@/features/transport/schemas";

import { db, tokens, type MockAccount } from "./db";
import {
  API,
  apiError,
  body,
  classSection,
  currentYear,
  fileResponse,
  idParam,
  isoNow,
  json,
  newId,
  noContent,
  notFound,
  paginate,
  pupils,
  route,
  scoped,
  today,
} from "./module-kit";

const T = `${API}/transport`;
const H = `${API}/hostel`;

function monthsOf(start: string, end: string): string[] {
  const out: string[] = [];
  let [y, m] = start.split("-").map(Number) as [number, number];
  const last = end.slice(0, 7);
  for (;;) {
    const key = `${y}-${String(m).padStart(2, "0")}`;
    if (key > last) break;
    out.push(`${key}-01`);
    m += 1;
    if (m > 12) {
      m = 1;
      y += 1;
    }
  }
  return out;
}

const transport = scoped(() => {
  const year = currentYear();
  const vehicles: TransportVehicle[] = [
    ["BUS-01", 40, "Ravi Kumar"],
    ["BUS-02", 30, "Sam Lee"],
  ].map(([no, cap, driver], i) => ({
    id: 9101 + i,
    vehicle_no: String(no),
    model: "Starbus",
    manufacture_year: 2020,
    registration_no: null,
    chassis_no: null,
    capacity: Number(cap),
    driver_name: String(driver),
    driver_licence: null,
    driver_phone: `+1555020${i}`,
    note: null,
    is_active: true,
    document_count: 0,
    assigned_students: 0,
    created_at: isoNow(),
  }));
  const routes: TransportRoute[] = ["North Loop", "Lake Road"].map((title, i) => ({
    id: 9201 + i,
    title,
    description: null,
    is_active: true,
    stop_count: 0,
    vehicle_count: 0,
    assigned_students: 0,
    created_at: isoNow(),
  }));
  const points: TransportPickupPoint[] = ["Clock Tower", "Market", "Lake View"].map((name, i) => ({
    id: 9301 + i,
    name,
    address: `${i + 1} Main Street`,
    latitude: null,
    longitude: null,
    route_count: 0,
    created_at: isoNow(),
  }));
  const stops = [
    {
      id: 9401,
      route_id: 9201,
      pickup_point_id: 9301,
      stop_order: 1,
      pickup_time: "07:10:00",
      drop_time: "15:40:00",
      distance_km: "3.50",
    },
    {
      id: 9402,
      route_id: 9201,
      pickup_point_id: 9302,
      stop_order: 2,
      pickup_time: "07:25:00",
      drop_time: "15:25:00",
      distance_km: "2.00",
    },
    {
      id: 9403,
      route_id: 9202,
      pickup_point_id: 9303,
      stop_order: 1,
      pickup_time: "07:05:00",
      drop_time: "15:50:00",
      distance_km: "6.00",
    },
  ];
  const links = [
    { id: 9501, route_id: 9201, vehicle_id: 9101 },
    { id: 9502, route_id: 9202, vehicle_id: 9102 },
  ];
  const fees = new Map<number, string>([
    [9301, "500.00"],
    [9302, "450.00"],
    [9303, "700.00"],
  ]);
  const months = monthsOf(year.start_date, year.end_date)
    .slice(0, 10)
    .map((month, i) => ({
      id: 9601 + i,
      month,
      due_date: `${month.slice(0, 8)}10`,
      fine_rule: { kind: "none" as const },
    }));
  const assignments: Omit<
    TransportAssignment,
    | "student_name"
    | "admission_no"
    | "class_section_label"
    | "route_title"
    | "pickup_point_name"
    | "vehicle_no"
    | "monthly_fee"
  >[] = [101, 102].map((sid, i) => ({
    id: 9701 + i,
    student_id: sid,
    enrollment_id: 5001 + (sid - 101),
    academic_year_id: year.id,
    route_id: 9201,
    pickup_point_id: 9301 + i,
    vehicle_id: 9101,
    start_date: year.start_date,
    end_date: null,
    status: "active",
    note: null,
    created_at: isoNow(),
  }));
  return {
    year,
    vehicles,
    routes,
    points,
    stops,
    links,
    fees,
    months,
    assignments,
    documents: [] as {
      id: number;
      vehicle_id: number;
      title: string;
      file_id: number;
      original_name: string;
      content_type: string;
      size_bytes: number;
      created_at: string;
    }[],
  };
});

function assignmentRead(
  a: ReturnType<typeof transport>["assignments"][number],
): TransportAssignment {
  const s = transport();
  const pupil = pupils().find((p) => p.id === a.student_id);
  return {
    ...a,
    student_name: pupil?.full_name ?? "",
    admission_no: pupil?.admission_no ?? "",
    class_section_label: classSection(pupil?.class_section_id)?.label ?? "",
    route_title: s.routes.find((r) => r.id === a.route_id)?.title ?? "",
    pickup_point_name: s.points.find((p) => p.id === a.pickup_point_id)?.name ?? "",
    vehicle_no: s.vehicles.find((v) => v.id === a.vehicle_id)?.vehicle_no ?? null,
    monthly_fee: s.fees.get(a.pickup_point_id) ?? null,
  };
}

function current(studentId: number) {
  return transport().assignments.find((a) => a.student_id === studentId && a.end_date === null);
}

function feeLines(studentId: number) {
  const s = transport();
  return s.assignments
    .filter(
      (a) => a.student_id === studentId && (a.end_date === null || a.end_date >= a.start_date),
    )
    .flatMap((a) =>
      s.months
        .filter(
          (m) =>
            m.month.slice(0, 7) >= a.start_date.slice(0, 7) &&
            (!a.end_date || m.month <= a.end_date),
        )
        .map((m) => {
          const amount = s.fees.get(a.pickup_point_id) ?? "0.00";
          const point = s.points.find((p) => p.id === a.pickup_point_id)?.name ?? "";
          return {
            month: m.month,
            assignment_id: a.id,
            pickup_point_id: a.pickup_point_id,
            pickup_point_name: point,
            fee_invoice_line_id: a.id * 100 + Number(m.month.slice(5, 7)),
            invoice_id: 9900 + studentId,
            description: `Transport fee (${point})`,
            amount,
            discount_amount: "0.00",
            paid_amount: "0.00",
            balance: amount,
            due_date: m.due_date,
            status: "unpaid" as const,
            locked: false,
          };
        }),
    );
}

function sum(values: string[]) {
  return values.reduce((acc, v) => acc + Number(v), 0).toFixed(2);
}

const SYNC = {
  students: 1,
  created: 0,
  updated: 0,
  removed: 0,
  unchanged: 0,
  kept_locked: 0,
  missing_fee_points: [],
};

function portalAccount(request: Request): MockAccount | null {
  const header = request.headers.get("authorization") ?? "";
  const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
  return db.accounts.find((a) => a.id === id && a.is_active) ?? null;
}

function portalRoute(handler: (sid: number) => Response) {
  return async ({
    request,
    params,
  }: {
    request: Request;
    params: Record<string, string | readonly string[] | undefined>;
  }) => {
    await delay(0);
    const user = portalAccount(request);
    if (!user) return apiError(401, "unauthorized", "Authentication required");
    if (user.user_type === "staff") return apiError(403, "permission_denied", "Portal only");
    const sid = Number(params.sid);
    const owned =
      user.user_type === "student" ? [user.student_id] : user.children.map((c) => c.student_id);
    if (!owned.includes(sid)) return notFound("Student");
    return handler(sid);
  };
}

const transportHandlers = [
  http.get(
    `${T}/vehicles`,
    route(
      [
        "vehicle:view",
        "assign_vehicle:view",
        "student_transport_fees:view",
        "transport_report:view",
      ],
      ({ url }) => {
        const s = transport();
        return paginate(
          s.vehicles.map((v) => ({
            ...v,
            document_count: s.documents.filter((d) => d.vehicle_id === v.id).length,
            assigned_students: s.assignments.filter((a) => a.vehicle_id === v.id && !a.end_date)
              .length,
          })),
          url,
          { searchFields: ["vehicle_no", "driver_name"] },
        );
      },
    ),
  ),
  http.post(
    `${T}/vehicles`,
    route("vehicle:add", async ({ request }) => {
      const input = await body<Partial<TransportVehicle>>(request);
      const row = {
        ...transport().vehicles[0],
        ...input,
        id: newId(),
        document_count: 0,
        assigned_students: 0,
        created_at: isoNow(),
      } as TransportVehicle;
      transport().vehicles.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${T}/vehicles/:id`,
    route("vehicle:edit", async ({ request, params }) => {
      const row = transport().vehicles.find((v) => v.id === idParam(params));
      if (!row) return notFound();
      Object.assign(row, await body(request));
      return json(row);
    }),
  ),
  http.delete(
    `${T}/vehicles/:id`,
    route("vehicle:delete", ({ params }) => {
      const s = transport();
      if (s.links.some((l) => l.vehicle_id === idParam(params)))
        return apiError(
          409,
          "in_use",
          "This vehicle is assigned to routes or students; deactivate it instead",
        );
      s.vehicles = s.vehicles.filter((v) => v.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${T}/vehicles/:id/documents`,
    route("vehicle:view", ({ params }) =>
      json(transport().documents.filter((d) => d.vehicle_id === idParam(params))),
    ),
  ),
  http.post(
    `${T}/vehicles/:id/documents`,
    route("vehicle:edit", async ({ request, params }) => {
      const form = await request.formData();
      const file = form.get("file") as File | null;
      const doc = {
        id: newId(),
        vehicle_id: idParam(params),
        title: String(form.get("title") ?? ""),
        file_id: newId(),
        original_name: file?.name ?? "file",
        content_type: file?.type ?? "application/octet-stream",
        size_bytes: file?.size ?? 0,
        created_at: isoNow(),
      };
      transport().documents.push(doc);
      return json(doc, 201);
    }),
  ),
  http.get(
    `${T}/vehicles/:id/documents/:docId/url`,
    route("vehicle:view", () => json({ url: "about:blank", expires_at: isoNow() })),
  ),
  http.delete(
    `${T}/vehicles/:id/documents/:docId`,
    route("vehicle:edit", ({ params }) => {
      const s = transport();
      s.documents = s.documents.filter((d) => d.id !== idParam(params, "docId"));
      return noContent();
    }),
  ),
  http.get(
    `${T}/routes`,
    route(
      [
        "route:view",
        "route_pickup_point:view",
        "assign_vehicle:view",
        "student_transport_fees:view",
        "transport_fees_master:view",
        "transport_report:view",
      ],
      ({ url }) => {
        const s = transport();
        return paginate(
          s.routes.map((r) => ({
            ...r,
            stop_count: s.stops.filter((x) => x.route_id === r.id).length,
            vehicle_count: s.links.filter((l) => l.route_id === r.id).length,
            assigned_students: s.assignments.filter((a) => a.route_id === r.id && !a.end_date)
              .length,
          })),
          url,
          { searchFields: ["title"] },
        );
      },
    ),
  ),
  http.post(
    `${T}/routes`,
    route("route:add", async ({ request }) => {
      const row = {
        ...(await body<Partial<TransportRoute>>(request)),
        id: newId(),
        stop_count: 0,
        vehicle_count: 0,
        assigned_students: 0,
        created_at: isoNow(),
      } as TransportRoute;
      transport().routes.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${T}/routes/:id`,
    route("route:edit", async ({ request, params }) => {
      const row = transport().routes.find((r) => r.id === idParam(params));
      if (!row) return notFound();
      Object.assign(row, await body(request));
      return json(row);
    }),
  ),
  http.delete(
    `${T}/routes/:id`,
    route("route:delete", ({ params }) => {
      const s = transport();
      if (s.stops.some((x) => x.route_id === idParam(params)))
        return apiError(
          409,
          "in_use",
          "This route has stops, vehicles or student assignments; deactivate it instead",
        );
      s.routes = s.routes.filter((r) => r.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${T}/pickup-points`,
    route(
      [
        "pickup_point:view",
        "route_pickup_point:view",
        "transport_fees_master:view",
        "student_transport_fees:view",
        "transport_report:view",
      ],
      ({ url }) => {
        const s = transport();
        const routeId = Number(url.searchParams.get("route_id") ?? 0);
        const rows = s.points
          .filter(
            (p) =>
              !routeId || s.stops.some((x) => x.route_id === routeId && x.pickup_point_id === p.id),
          )
          .map((p) => ({
            ...p,
            route_count: s.stops.filter((x) => x.pickup_point_id === p.id).length,
          }));
        return paginate(rows, url, { searchFields: ["name", "address"] });
      },
    ),
  ),
  http.post(
    `${T}/pickup-points`,
    route("pickup_point:add", async ({ request }) => {
      const row = {
        ...(await body<Partial<TransportPickupPoint>>(request)),
        id: newId(),
        route_count: 0,
        created_at: isoNow(),
      } as TransportPickupPoint;
      transport().points.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${T}/pickup-points/:id`,
    route("pickup_point:edit", async ({ request, params }) => {
      const row = transport().points.find((p) => p.id === idParam(params));
      if (!row) return notFound();
      Object.assign(row, await body(request));
      return json(row);
    }),
  ),
  http.delete(
    `${T}/pickup-points/:id`,
    route("pickup_point:delete", ({ params }) => {
      const s = transport();
      if (s.stops.some((x) => x.pickup_point_id === idParam(params)))
        return apiError(
          409,
          "in_use",
          "This pickup point is on a route, has a fee or has student assignments",
        );
      s.points = s.points.filter((p) => p.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${T}/route-stops`,
    route(
      ["route_pickup_point:view", "student_transport_fees:view", "transport_report:view"],
      ({ url }) => {
        const s = transport();
        const routeId = Number(url.searchParams.get("route_id") ?? 0);
        const rows: TransportRouteStop[] = s.stops
          .filter((x) => !routeId || x.route_id === routeId)
          .sort((a, b) => a.route_id - b.route_id || a.stop_order - b.stop_order)
          .map((x) => {
            const point = s.points.find((p) => p.id === x.pickup_point_id);
            return {
              ...x,
              route_title: s.routes.find((r) => r.id === x.route_id)?.title ?? "",
              pickup_point_name: point?.name ?? "",
              address: point?.address ?? null,
              latitude: null,
              longitude: null,
              assigned_students: s.assignments.filter(
                (a) =>
                  a.route_id === x.route_id &&
                  a.pickup_point_id === x.pickup_point_id &&
                  !a.end_date,
              ).length,
            };
          });
        return paginate(rows, url);
      },
    ),
  ),
  http.post(
    `${T}/routes/:id/stops`,
    route("route_pickup_point:add", async ({ request, params }) => {
      const s = transport();
      const input = await body<{
        pickup_point_id: number;
        pickup_time: string | null;
        drop_time: string | null;
        distance_km: string | null;
      }>(request);
      if (
        s.stops.some(
          (x) => x.route_id === idParam(params) && x.pickup_point_id === input.pickup_point_id,
        )
      )
        return apiError(409, "duplicate_stop", "This pickup point is already on the route");
      const stop = {
        id: newId(),
        route_id: idParam(params),
        pickup_point_id: input.pickup_point_id,
        stop_order: s.stops.filter((x) => x.route_id === idParam(params)).length + 1,
        pickup_time: input.pickup_time,
        drop_time: input.drop_time,
        distance_km: input.distance_km,
      };
      s.stops.push(stop as (typeof s.stops)[number]);
      return json(stop, 201);
    }),
  ),
  http.put(
    `${T}/routes/:id/stops/order`,
    route("route_pickup_point:edit", async ({ request }) => {
      const { stop_ids } = await body<{ stop_ids: number[] }>(request);
      stop_ids.forEach((id, i) => {
        const stop = transport().stops.find((x) => x.id === id);
        if (stop) stop.stop_order = i + 1;
      });
      return json([]);
    }),
  ),
  http.patch(
    `${T}/route-stops/:id`,
    route("route_pickup_point:edit", async ({ request, params }) => {
      const stop = transport().stops.find((x) => x.id === idParam(params));
      if (!stop) return notFound("Stop");
      Object.assign(stop, await body(request));
      return json(stop);
    }),
  ),
  http.delete(
    `${T}/route-stops/:id`,
    route("route_pickup_point:delete", ({ params }) => {
      const s = transport();
      s.stops = s.stops.filter((x) => x.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${T}/route-vehicles`,
    route(["assign_vehicle:view", "student_transport_fees:view"], ({ url }) => {
      const s = transport();
      const routeId = Number(url.searchParams.get("route_id") ?? 0);
      const rows = s.links
        .filter((l) => !routeId || l.route_id === routeId)
        .map((l) => {
          const v = s.vehicles.find((x) => x.id === l.vehicle_id);
          return {
            id: l.id,
            academic_year_id: s.year.id,
            route_id: l.route_id,
            route_title: s.routes.find((r) => r.id === l.route_id)?.title ?? "",
            vehicle_id: l.vehicle_id,
            vehicle_no: v?.vehicle_no ?? "",
            vehicle_model: v?.model ?? null,
            capacity: v?.capacity ?? 0,
            driver_name: v?.driver_name ?? null,
            driver_phone: v?.driver_phone ?? null,
            assigned_students: s.assignments.filter(
              (a) => a.vehicle_id === l.vehicle_id && a.route_id === l.route_id && !a.end_date,
            ).length,
          };
        });
      return paginate(rows, url);
    }),
  ),
  http.post(
    `${T}/route-vehicles`,
    route("assign_vehicle:add", async ({ request }) => {
      const input = await body<{ route_id: number; vehicle_id: number }>(request);
      const s = transport();
      if (s.links.some((l) => l.route_id === input.route_id && l.vehicle_id === input.vehicle_id))
        return apiError(
          409,
          "duplicate",
          "This vehicle already serves the route in this academic year",
        );
      const link = { id: newId(), ...input };
      s.links.push(link);
      return json(
        {
          ...link,
          academic_year_id: s.year.id,
          route_title: "",
          vehicle_no: "",
          vehicle_model: null,
          capacity: 0,
          driver_name: null,
          driver_phone: null,
          assigned_students: 0,
        },
        201,
      );
    }),
  ),
  http.delete(
    `${T}/route-vehicles/:id`,
    route("assign_vehicle:delete", ({ params }) => {
      const s = transport();
      s.links = s.links.filter((l) => l.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${T}/fee-master`,
    route("transport_fees_master:view", () => json(feeMaster())),
  ),
  http.put(
    `${T}/fee-master/schedule`,
    route("transport_fees_master:edit", async ({ request }) => {
      const { months } = await body<{
        months: { month: string; due_date: string; fine_rule: { kind: "none" } }[];
      }>(request);
      transport().months = months.map((m) => ({ id: newId(), ...m }));
      return json(feeMaster());
    }),
  ),
  http.put(
    `${T}/fee-master/pickup-point-fees`,
    route("transport_fees_master:edit", async ({ request }) => {
      const { fees } = await body<{ fees: { pickup_point_id: number; amount: string | null }[] }>(
        request,
      );
      for (const f of fees) {
        if (f.amount) transport().fees.set(f.pickup_point_id, f.amount);
        else transport().fees.delete(f.pickup_point_id);
      }
      return json(feeMaster());
    }),
  ),
  http.get(
    `${T}/students`,
    route("student_transport_fees:view", ({ url }) => {
      const rows = pupils().map((p) => {
        const lines = feeLines(p.id);
        const a = current(p.id);
        return {
          student_id: p.id,
          enrollment_id: p.enrollment_id,
          admission_no: p.admission_no,
          student_name: p.full_name,
          class_section_id: p.class_section_id,
          class_section_label: classSection(p.class_section_id)?.label ?? "",
          roll_no: p.roll_no,
          assignment: a ? assignmentRead(a) : null,
          billed_total: sum(lines.map((l) => l.amount)),
          paid_total: "0.00",
          balance: sum(lines.map((l) => l.balance)),
        };
      });
      return paginate(rows, url, {
        searchFields: ["student_name", "admission_no"],
        filter: (row, p) => {
          const cs = p.get("class_section_id");
          const assigned = p.get("assigned");
          const routeId = p.get("route_id");
          return (
            (!cs || row.class_section_id === Number(cs)) &&
            (!assigned || (assigned === "true") === (row.assignment !== null)) &&
            (!routeId || row.assignment?.route_id === Number(routeId))
          );
        },
      });
    }),
  ),
  http.get(
    `${T}/students/:id`,
    route("student_transport_fees:view", ({ params }) => {
      const p = pupils().find((x) => x.id === idParam(params));
      if (!p) return notFound("Student");
      const lines = feeLines(p.id);
      return json({
        student_id: p.id,
        enrollment_id: p.enrollment_id,
        admission_no: p.admission_no,
        student_name: p.full_name,
        class_section_label: classSection(p.class_section_id)?.label ?? null,
        academic_year_id: transport().year.id,
        assignments: transport()
          .assignments.filter((a) => a.student_id === p.id)
          .map(assignmentRead),
        fee_lines: lines,
        billed_total: sum(lines.map((l) => l.amount)),
        paid_total: "0.00",
        balance: sum(lines.map((l) => l.balance)),
      });
    }),
  ),
  http.post(
    `${T}/assignments`,
    route("student_transport_fees:add", async ({ request }) => {
      const input = await body<{
        student_id: number;
        route_id: number;
        pickup_point_id: number;
        vehicle_id: number | null;
        start_date: string | null;
        note: string | null;
      }>(request);
      if (current(input.student_id))
        return apiError(
          409,
          "already_assigned",
          "The student already has transport; change or cancel it instead",
        );
      const p = pupils().find((x) => x.id === input.student_id);
      const row = {
        id: newId(),
        student_id: input.student_id,
        enrollment_id: p?.enrollment_id ?? 0,
        academic_year_id: transport().year.id,
        route_id: input.route_id,
        pickup_point_id: input.pickup_point_id,
        vehicle_id: input.vehicle_id,
        start_date: input.start_date ?? today(),
        end_date: null,
        status: "active" as const,
        note: input.note,
        created_at: isoNow(),
      };
      transport().assignments.push(row);
      return json(
        {
          assignment: assignmentRead(row),
          sync: { ...SYNC, created: feeLines(row.student_id).length },
        },
        201,
      );
    }),
  ),
  http.post(
    `${T}/assignments/:id/change`,
    route("student_transport_fees:edit", async ({ request, params }) => {
      const old = transport().assignments.find((a) => a.id === idParam(params));
      if (!old || old.end_date)
        return apiError(409, "assignment_closed", "This transport assignment has already ended");
      const input = await body<{
        route_id: number;
        pickup_point_id: number;
        vehicle_id: number | null;
        effective_date: string;
        note: string | null;
      }>(request);
      old.end_date = input.effective_date;
      old.status = "changed";
      const row = {
        ...old,
        id: newId(),
        route_id: input.route_id,
        pickup_point_id: input.pickup_point_id,
        vehicle_id: input.vehicle_id,
        start_date: input.effective_date,
        end_date: null,
        status: "active" as const,
        note: input.note,
      };
      transport().assignments.push(row);
      return json({ assignment: assignmentRead(row), sync: { ...SYNC, updated: 1 } });
    }),
  ),
  http.post(
    `${T}/assignments/:id/cancel`,
    route("student_transport_fees:edit", async ({ request, params }) => {
      const row = transport().assignments.find((a) => a.id === idParam(params));
      if (!row || row.end_date)
        return apiError(409, "assignment_closed", "This transport assignment has already ended");
      const input = await body<{ effective_date: string }>(request);
      row.end_date = input.effective_date;
      row.status = "cancelled";
      return json({ assignment: assignmentRead(row), sync: { ...SYNC, removed: 1 } });
    }),
  ),
  http.post(
    `${T}/fees/generate`,
    route("student_transport_fees:edit", () =>
      json({ ...SYNC, students: transport().assignments.length, unchanged: 10 }),
    ),
  ),
  http.get(
    `${T}/reports/students`,
    route("transport_report:view", ({ url }) => {
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", "transport-students.csv");
      const s = transport();
      const rows = s.assignments
        .filter((a) => !a.end_date)
        .map((a) => {
          const r = assignmentRead(a);
          const stop = s.stops.find(
            (x) => x.route_id === a.route_id && x.pickup_point_id === a.pickup_point_id,
          );
          const v = s.vehicles.find((x) => x.id === a.vehicle_id);
          const p = pupils().find((x) => x.id === a.student_id);
          return {
            assignment_id: a.id,
            student_id: a.student_id,
            admission_no: r.admission_no,
            student_name: r.student_name,
            class_section_label: r.class_section_label,
            guardian_name: p?.guardian_name ?? null,
            guardian_phone: p?.guardian_phone ?? null,
            route_title: r.route_title,
            pickup_point_name: r.pickup_point_name,
            stop_order: stop?.stop_order ?? null,
            pickup_time: stop?.pickup_time ?? null,
            drop_time: stop?.drop_time ?? null,
            distance_km: stop?.distance_km ?? null,
            vehicle_no: v?.vehicle_no ?? null,
            driver_name: v?.driver_name ?? null,
            driver_phone: v?.driver_phone ?? null,
            monthly_fee: r.monthly_fee,
            start_date: a.start_date,
            end_date: a.end_date,
          };
        });
      return paginate(rows, url, { searchFields: ["student_name", "admission_no"] });
    }),
  ),
  http.get(
    `${T}/reports/summary`,
    route("transport_report:view", ({ url }) => {
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", "transport-summary.csv");
      const s = transport();
      const groupBy = url.searchParams.get("group_by") ?? "route";
      const live = s.assignments.filter((a) => !a.end_date);
      const rows =
        groupBy === "vehicle"
          ? s.vehicles.map((v) => ({
              id: v.id,
              label: v.vehicle_no,
              students: live.filter((a) => a.vehicle_id === v.id).length,
              vehicles: 1,
              capacity: v.capacity,
              monthly_fee: null,
            }))
          : groupBy === "pickup_point"
            ? s.points.map((p) => ({
                id: p.id,
                label: p.name,
                students: live.filter((a) => a.pickup_point_id === p.id).length,
                vehicles: 0,
                capacity: null,
                monthly_fee: s.fees.get(p.id) ?? null,
              }))
            : s.routes.map((r) => ({
                id: r.id,
                label: r.title,
                students: live.filter((a) => a.route_id === r.id).length,
                vehicles: s.links.filter((l) => l.route_id === r.id).length,
                capacity: null,
                monthly_fee: null,
              }));
      return json({
        academic_year_id: s.year.id,
        as_of: today(),
        group_by: groupBy,
        rows,
        total_students: live.length,
      });
    }),
  ),
  http.get(
    `${API}/portal/students/:sid/transport`,
    portalRoute((sid) => {
      const s = transport();
      const a = current(sid);
      const base = {
        student_id: sid,
        academic_year_id: s.year.id,
        academic_year_name: s.year.name,
      };
      if (!a) return json({ ...base, assignment: null, vehicles: [], stops: [] });
      const point = s.points.find((p) => p.id === a.pickup_point_id);
      const mine = s.stops.find(
        (x) => x.route_id === a.route_id && x.pickup_point_id === a.pickup_point_id,
      );
      const v = s.vehicles.find((x) => x.id === a.vehicle_id);
      return json({
        ...base,
        assignment: {
          route_title: s.routes.find((r) => r.id === a.route_id)?.title ?? "",
          pickup_point_name: point?.name ?? "",
          pickup_point_address: point?.address ?? null,
          latitude: null,
          longitude: null,
          pickup_time: mine?.pickup_time ?? null,
          drop_time: mine?.drop_time ?? null,
          distance_km: mine?.distance_km ?? null,
          start_date: a.start_date,
          end_date: a.end_date,
          monthly_fee: s.fees.get(a.pickup_point_id) ?? null,
        },
        vehicles: v
          ? [
              {
                vehicle_no: v.vehicle_no,
                model: v.model,
                driver_name: v.driver_name,
                driver_phone: v.driver_phone,
              },
            ]
          : [],
        stops: s.stops
          .filter((x) => x.route_id === a.route_id)
          .sort((x, y) => x.stop_order - y.stop_order)
          .map((x) => ({
            stop_order: x.stop_order,
            pickup_point_name: s.points.find((p) => p.id === x.pickup_point_id)?.name ?? "",
            pickup_time: x.pickup_time,
            drop_time: x.drop_time,
            distance_km: x.distance_km,
            is_mine: x.pickup_point_id === a.pickup_point_id,
          })),
      });
    }),
  ),
];

function feeMaster() {
  const s = transport();
  return {
    academic_year_id: s.year.id,
    academic_year_name: s.year.name,
    year_start: s.year.start_date,
    year_end: s.year.end_date,
    available_months: monthsOf(s.year.start_date, s.year.end_date),
    months: s.months.map((m) => ({ ...m, billed_lines: 0 })),
    pickup_point_fees: s.points.map((p) => ({
      pickup_point_id: p.id,
      pickup_point_name: p.name,
      amount: s.fees.get(p.id) ?? null,
      route_titles: s.stops
        .filter((x) => x.pickup_point_id === p.id)
        .map((x) => s.routes.find((r) => r.id === x.route_id)?.title ?? ""),
      assigned_students: s.assignments.filter((a) => a.pickup_point_id === p.id && !a.end_date)
        .length,
    })),
  };
}

/* ----------------------------------- Hostel ----------------------------------- */

type MockRoom = Omit<
  HostelRoom,
  "hostel_name" | "hostel_kind" | "room_type_name" | "occupied" | "available"
>;

const hostelState = scoped(() => {
  const year = currentYear();
  const hostels: Hostel[] = [
    {
      id: 9801,
      name: "Boys Block",
      kind: "boys",
      address: "North campus",
      intake: 120,
      warden_staff_id: null,
      warden_name: null,
      phone: null,
      description: null,
      is_active: true,
      room_count: 0,
      beds: 0,
      occupied: 0,
      created_at: isoNow(),
    },
    {
      id: 9802,
      name: "Girls Block",
      kind: "girls",
      address: "South campus",
      intake: 100,
      warden_staff_id: null,
      warden_name: null,
      phone: null,
      description: null,
      is_active: true,
      room_count: 0,
      beds: 0,
      occupied: 0,
      created_at: isoNow(),
    },
  ];
  const types: HostelRoomType[] = [
    { id: 9811, name: "Dormitory", description: null, room_count: 0, created_at: isoNow() },
    { id: 9812, name: "Double", description: null, room_count: 0, created_at: isoNow() },
  ];
  const rooms: MockRoom[] = [
    {
      id: 9821,
      hostel_id: 9801,
      room_type_id: 9811,
      room_no: "101",
      floor: "1",
      beds: 4,
      cost_per_bed: "1200.00",
      description: null,
      is_active: true,
      created_at: isoNow(),
    },
    {
      id: 9822,
      hostel_id: 9801,
      room_type_id: 9812,
      room_no: "102",
      floor: "1",
      beds: 2,
      cost_per_bed: "1500.00",
      description: null,
      is_active: true,
      created_at: isoNow(),
    },
    {
      id: 9823,
      hostel_id: 9802,
      room_type_id: 9811,
      room_no: "201",
      floor: "2",
      beds: 4,
      cost_per_bed: "1200.00",
      description: null,
      is_active: true,
      created_at: isoNow(),
    },
  ];
  const allocations = [
    {
      id: 9831,
      student_id: 101,
      room_id: 9823,
      bed_label: "A" as string | null,
      start_date: year.start_date,
      end_date: null as string | null,
      status: "active" as HostelAllocation["status"],
      note: null as string | null,
      created_at: isoNow(),
    },
  ];
  const periods = [
    {
      id: 9841,
      label: "Term 1",
      start_date: year.start_date,
      due_date: year.start_date.replace(/-\d\d$/, "-15"),
      fine_rule: { kind: "none" as const },
    },
  ];
  return { year, hostels, types, rooms, allocations, periods };
});

function roomRead(r: ReturnType<typeof hostelState>["rooms"][number]): HostelRoom {
  const s = hostelState();
  const hostel = s.hostels.find((h) => h.id === r.hostel_id);
  const occupied = s.allocations.filter((a) => a.room_id === r.id && !a.end_date).length;
  return {
    ...r,
    hostel_name: hostel?.name ?? "",
    hostel_kind: hostel?.kind ?? "mixed",
    room_type_name: s.types.find((t) => t.id === r.room_type_id)?.name ?? "",
    occupied,
    available: Math.max(r.beds - occupied, 0),
  };
}

function allocationRead(
  a: ReturnType<typeof hostelState>["allocations"][number],
): HostelAllocation {
  const s = hostelState();
  const room = s.rooms.find((r) => r.id === a.room_id);
  const p = pupils().find((x) => x.id === a.student_id);
  return {
    ...a,
    student_name: p?.full_name ?? "",
    admission_no: p?.admission_no ?? "",
    gender: p?.gender ?? null,
    enrollment_id: p?.enrollment_id ?? 0,
    class_section_label: classSection(p?.class_section_id)?.label ?? "",
    academic_year_id: s.year.id,
    hostel_id: room?.hostel_id ?? 0,
    hostel_name: s.hostels.find((h) => h.id === room?.hostel_id)?.name ?? "",
    room_no: room?.room_no ?? "",
    room_type_name: s.types.find((t) => t.id === room?.room_type_id)?.name ?? "",
    cost_per_bed: room?.cost_per_bed ?? "0.00",
  };
}

const HOSTEL_SYNC = {
  students: 1,
  created: 1,
  updated: 0,
  removed: 0,
  unchanged: 0,
  kept_locked: 0,
  unpriced_rooms: [],
};

const hostelHandlers = [
  http.get(
    `${H}/hostels`,
    route(["hostel:view", "hostel_room:view", "hostel_report:view"], ({ url }) => {
      const s = hostelState();
      return paginate(
        s.hostels.map((h) => {
          const rooms = s.rooms.filter((r) => r.hostel_id === h.id);
          return {
            ...h,
            room_count: rooms.length,
            beds: rooms.reduce((n, r) => n + r.beds, 0),
            occupied: rooms.reduce((n, r) => n + roomRead(r).occupied, 0),
          };
        }),
        url,
        { searchFields: ["name"] },
      );
    }),
  ),
  http.post(
    `${H}/hostels`,
    route("hostel:add", async ({ request }) => {
      const row = {
        ...(await body<Partial<Hostel>>(request)),
        id: newId(),
        warden_name: null,
        room_count: 0,
        beds: 0,
        occupied: 0,
        created_at: isoNow(),
      } as Hostel;
      hostelState().hostels.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${H}/hostels/:id`,
    route("hostel:edit", async ({ request, params }) => {
      const row = hostelState().hostels.find((h) => h.id === idParam(params));
      if (!row) return notFound();
      Object.assign(row, await body(request));
      return json(row);
    }),
  ),
  http.delete(
    `${H}/hostels/:id`,
    route("hostel:delete", ({ params }) => {
      const s = hostelState();
      if (s.rooms.some((r) => r.hostel_id === idParam(params)))
        return apiError(409, "in_use", "This hostel has rooms; delete them first or deactivate it");
      s.hostels = s.hostels.filter((h) => h.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${H}/warden-options`,
    route(["hostel:add", "hostel:edit"], ({ url }) =>
      paginate(
        db.accounts
          .filter((a) => a.staff_id)
          .map((a) => ({
            id: a.staff_id as number,
            employee_id: `EMP${a.staff_id}`,
            full_name: a.full_name,
            is_active: a.is_active,
          })),
        url,
        { searchFields: ["full_name"] },
      ),
    ),
  ),
  http.get(
    `${H}/room-types`,
    route(["room_type:view", "hostel_room:view"], ({ url }) => {
      const s = hostelState();
      return paginate(
        s.types.map((t) => ({
          ...t,
          room_count: s.rooms.filter((r) => r.room_type_id === t.id).length,
        })),
        url,
        { searchFields: ["name"] },
      );
    }),
  ),
  http.post(
    `${H}/room-types`,
    route("room_type:add", async ({ request }) => {
      const row = {
        ...(await body<Partial<HostelRoomType>>(request)),
        id: newId(),
        room_count: 0,
        created_at: isoNow(),
      } as HostelRoomType;
      hostelState().types.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${H}/room-types/:id`,
    route("room_type:edit", async ({ request, params }) => {
      const row = hostelState().types.find((t) => t.id === idParam(params));
      if (!row) return notFound();
      Object.assign(row, await body(request));
      return json(row);
    }),
  ),
  http.delete(
    `${H}/room-types/:id`,
    route("room_type:delete", ({ params }) => {
      const s = hostelState();
      if (s.rooms.some((r) => r.room_type_id === idParam(params)))
        return apiError(409, "in_use", "Rooms use this room type");
      s.types = s.types.filter((t) => t.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${H}/rooms`,
    route(["hostel_room:view", "hostel_report:view"], ({ url }) =>
      paginate(hostelState().rooms.map(roomRead), url, {
        searchFields: ["room_no", "hostel_name"],
        filter: (row, p) =>
          (!p.get("hostel_id") || row.hostel_id === Number(p.get("hostel_id"))) &&
          (p.get("available") !== "true" || row.available > 0),
      }),
    ),
  ),
  http.post(
    `${H}/rooms`,
    route("hostel_room:add", async ({ request }) => {
      const row = { ...(await body<MockRoom>(request)), id: newId(), created_at: isoNow() };
      hostelState().rooms.push(row);
      return json(roomRead(row), 201);
    }),
  ),
  http.patch(
    `${H}/rooms/:id`,
    route("hostel_room:edit", async ({ request, params }) => {
      const row = hostelState().rooms.find((r) => r.id === idParam(params));
      if (!row) return notFound();
      Object.assign(row, await body(request));
      return json(roomRead(row));
    }),
  ),
  http.delete(
    `${H}/rooms/:id`,
    route("hostel_room:delete", ({ params }) => {
      const s = hostelState();
      if (s.allocations.some((a) => a.room_id === idParam(params)))
        return apiError(
          409,
          "in_use",
          "Students have been allocated to this room (history is kept); deactivate it instead",
        );
      s.rooms = s.rooms.filter((r) => r.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${H}/students`,
    route("hostel_room:view", ({ url }) => {
      const s = hostelState();
      const rows = pupils().map((p) => {
        const a = s.allocations.find((x) => x.student_id === p.id && !x.end_date);
        return {
          student_id: p.id,
          enrollment_id: p.enrollment_id,
          admission_no: p.admission_no,
          student_name: p.full_name,
          gender: p.gender,
          class_section_id: p.class_section_id,
          class_section_label: classSection(p.class_section_id)?.label ?? "",
          roll_no: p.roll_no,
          allocation: a ? allocationRead(a) : null,
          billed_total: a ? allocationRead(a).cost_per_bed : "0.00",
          paid_total: "0.00",
          balance: a ? allocationRead(a).cost_per_bed : "0.00",
        };
      });
      return paginate(rows, url, {
        searchFields: ["student_name", "admission_no"],
        filter: (row, p) =>
          (!p.get("class_section_id") ||
            row.class_section_id === Number(p.get("class_section_id"))) &&
          (!p.get("allocated") || (p.get("allocated") === "true") === (row.allocation !== null)),
      });
    }),
  ),
  http.get(
    `${H}/students/:id`,
    route("hostel_room:view", ({ params }) => {
      const p = pupils().find((x) => x.id === idParam(params));
      if (!p) return notFound("Student");
      const s = hostelState();
      return json({
        student_id: p.id,
        enrollment_id: p.enrollment_id,
        admission_no: p.admission_no,
        student_name: p.full_name,
        class_section_label: classSection(p.class_section_id)?.label ?? null,
        academic_year_id: s.year.id,
        allocations: s.allocations.filter((a) => a.student_id === p.id).map(allocationRead),
        fee_lines: [],
        billed_total: "0.00",
        paid_total: "0.00",
        balance: "0.00",
      });
    }),
  ),
  http.post(
    `${H}/allocations`,
    route("hostel_room:add", async ({ request }) => {
      const input = await body<{
        student_id: number;
        room_id: number;
        bed_label: string | null;
        start_date: string | null;
        note: string | null;
      }>(request);
      const s = hostelState();
      const room = s.rooms.find((r) => r.id === input.room_id);
      if (!room) return apiError(422, "validation_error", "Unknown room");
      if (roomRead(room).available <= 0)
        return apiError(409, "room_full", `Room ${room.room_no} is full (${room.beds} beds)`);
      const row = {
        id: newId(),
        student_id: input.student_id,
        room_id: input.room_id,
        bed_label: input.bed_label,
        start_date: input.start_date ?? today(),
        end_date: null,
        status: "active" as const,
        note: input.note,
        created_at: isoNow(),
      };
      s.allocations.push(row);
      return json({ allocation: allocationRead(row), sync: HOSTEL_SYNC }, 201);
    }),
  ),
  http.post(
    `${H}/allocations/:id/transfer`,
    route("hostel_room:edit", async ({ request, params }) => {
      const s = hostelState();
      const old = s.allocations.find((a) => a.id === idParam(params));
      if (!old || old.end_date)
        return apiError(409, "allocation_closed", "This allocation has already ended");
      const input = await body<{
        room_id: number;
        bed_label: string | null;
        effective_date: string;
        note: string | null;
      }>(request);
      old.end_date = input.effective_date;
      old.status = "transferred";
      const row = {
        ...old,
        id: newId(),
        room_id: input.room_id,
        bed_label: input.bed_label,
        start_date: input.effective_date,
        end_date: null,
        status: "active" as const,
        note: input.note,
      };
      s.allocations.push(row);
      return json({ allocation: allocationRead(row), sync: HOSTEL_SYNC });
    }),
  ),
  http.post(
    `${H}/allocations/:id/vacate`,
    route("hostel_room:edit", async ({ request, params }) => {
      const row = hostelState().allocations.find((a) => a.id === idParam(params));
      if (!row || row.end_date)
        return apiError(409, "allocation_closed", "This allocation has already ended");
      row.end_date = (await body<{ vacate_date: string }>(request)).vacate_date;
      row.status = "vacated";
      return json({
        allocation: allocationRead(row),
        sync: { ...HOSTEL_SYNC, created: 0, removed: 1 },
      });
    }),
  ),
  http.get(
    `${H}/fee-schedule`,
    route("hostel:view", () => json(schedule())),
  ),
  http.put(
    `${H}/fee-schedule`,
    route("hostel:edit", async ({ request }) => {
      const { periods } = await body<{
        periods: {
          label: string;
          start_date: string;
          due_date: string;
          fine_rule: { kind: "none" };
        }[];
      }>(request);
      hostelState().periods = periods.map((p) => ({ id: newId(), ...p }));
      return json(schedule());
    }),
  ),
  http.post(
    `${H}/fees/generate`,
    route("hostel_room:edit", () => json({ ...HOSTEL_SYNC, created: 0, unchanged: 1 })),
  ),
  http.get(
    `${H}/reports/occupancy`,
    route("hostel_report:view", ({ url }) => {
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", "hostel-occupancy.csv");
      const s = hostelState();
      const groupBy = url.searchParams.get("group_by") === "room" ? "room" : "hostel";
      const pct = (o: number, b: number) => (b ? ((o * 100) / b).toFixed(2) : "0.00");
      const rows =
        groupBy === "room"
          ? s.rooms.map((r) => {
              const read = roomRead(r);
              return {
                id: r.id,
                label: r.room_no,
                hostel_name: read.hostel_name,
                room_type_name: read.room_type_name,
                beds: r.beds,
                occupied: read.occupied,
                available: read.available,
                occupancy_percent: pct(read.occupied, r.beds),
              };
            })
          : s.hostels.map((h) => {
              const rooms = s.rooms.filter((r) => r.hostel_id === h.id).map(roomRead);
              const beds = rooms.reduce((n, r) => n + r.beds, 0);
              const occ = rooms.reduce((n, r) => n + r.occupied, 0);
              return {
                id: h.id,
                label: h.name,
                hostel_name: h.name,
                room_type_name: null,
                beds,
                occupied: occ,
                available: beds - occ,
                occupancy_percent: pct(occ, beds),
              };
            });
      return json({
        academic_year_id: s.year.id,
        as_of: today(),
        group_by: groupBy,
        rows,
        total_beds: rows.reduce((n, r) => n + r.beds, 0),
        total_occupied: rows.reduce((n, r) => n + r.occupied, 0),
      });
    }),
  ),
  http.get(
    `${H}/reports/students`,
    route("hostel_report:view", ({ url }) => {
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", "hostel-students.csv");
      const rows = hostelState()
        .allocations.filter((a) => !a.end_date)
        .map((a) => {
          const r = allocationRead(a);
          const room = hostelState().rooms.find((x) => x.id === a.room_id);
          return {
            allocation_id: a.id,
            student_id: a.student_id,
            admission_no: r.admission_no,
            student_name: r.student_name,
            gender: r.gender,
            class_section_label: r.class_section_label,
            guardian_name: null,
            guardian_phone: null,
            hostel_name: r.hostel_name,
            room_no: r.room_no,
            floor: room?.floor ?? null,
            room_type_name: r.room_type_name,
            bed_label: a.bed_label,
            cost_per_bed: r.cost_per_bed,
            start_date: a.start_date,
            end_date: a.end_date,
          };
        });
      return paginate(rows, url, { searchFields: ["student_name", "admission_no"] });
    }),
  ),
  http.get(
    `${API}/portal/students/:sid/hostel`,
    portalRoute((sid) => {
      const s = hostelState();
      const a = s.allocations.find((x) => x.student_id === sid && !x.end_date);
      const base = {
        student_id: sid,
        academic_year_id: s.year.id,
        academic_year_name: s.year.name,
      };
      if (!a) return json({ ...base, allocation: null });
      const room = s.rooms.find((r) => r.id === a.room_id);
      const hostel = s.hostels.find((h) => h.id === room?.hostel_id);
      return json({
        ...base,
        allocation: {
          hostel_name: hostel?.name ?? "",
          hostel_kind: hostel?.kind ?? "mixed",
          hostel_address: hostel?.address ?? null,
          hostel_phone: hostel?.phone ?? null,
          warden_name: hostel?.warden_name ?? null,
          room_no: room?.room_no ?? "",
          floor: room?.floor ?? null,
          room_type_name: s.types.find((t) => t.id === room?.room_type_id)?.name ?? "",
          bed_label: a.bed_label,
          beds: room?.beds ?? 0,
          roommates: s.allocations.filter(
            (x) => x.room_id === a.room_id && !x.end_date && x.id !== a.id,
          ).length,
          cost_per_bed: room?.cost_per_bed ?? "0.00",
          start_date: a.start_date,
          end_date: a.end_date,
        },
      });
    }),
  ),
];

function schedule() {
  const s = hostelState();
  const sorted = [...s.periods].sort((a, b) => a.start_date.localeCompare(b.start_date));
  return {
    academic_year_id: s.year.id,
    academic_year_name: s.year.name,
    year_start: s.year.start_date,
    year_end: s.year.end_date,
    periods: sorted.map((p, i) => ({
      ...p,
      end_date: sorted[i + 1]?.start_date ?? s.year.end_date,
      billed_lines: 0,
    })),
  };
}

export const transportHostelHandlers = [...transportHandlers, ...hostelHandlers];
