-- Run this in Supabase SQL Editor once. Then the app calls this via PostgREST RPC
-- after each successful /calculate run (see app.py).
--
-- Optional: restrict who can execute in Dashboard → Database → Functions → resident_payer_totals.

create or replace function public.resident_payer_totals()
returns table (
  resident_name text,
  resident_number text,
  payer_name text,
  total_updated_cost numeric
)
language sql
stable
security invoker
set search_path = public
as $$
  select
    "Resident Name"::text as resident_name,
    "Resident Number"::text as resident_number,
    "Payer Name"::text as payer_name,
    sum("UpdatedCost")::numeric as total_updated_cost
  from public.test_supabase
  group by
    "Resident Name",
    "Resident Number",
    "Payer Name";
$$;

grant execute on function public.resident_payer_totals() to authenticated;
grant execute on function public.resident_payer_totals() to service_role;
