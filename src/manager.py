"""
Manager class for handling apartment management operations.
"""

from typing import List
from datetime import datetime

from src.models import (
    Apartment,
    Bill,
    Parameters,
    Tenant,
    ApartmentEvent,
    TenantBlacklistEntry,
    TenantSettlement,
    Transfer,
    ApartmentSettlement,
)


class Manager:
    """
    Manager class responsible for loading data and providing methods
    to manage apartments, tenants, transfers, bills, and apartment events.
    """

    def __init__(self, parameters: Parameters):
        """Create a manager and load the core data from the JSON files.
        :param parameters: Paths to the data files and the transfer limits.
        :raises FileNotFoundError: If one of the data files does not exist.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> len(manager.tenants)
            3
        """
        self.parameters = parameters

        self.apartments = {}
        self.tenants = {}
        self.transfers = []
        self.bills = []
        self.tenants_blacklist = []
        self.apartment_events = []

        self.load_data()

    def load_data(self):
        """Load data from JSON files specified in the parameters.
        Replaces apartments, tenants, transfers, bills and the blacklist (not events).
        :raises FileNotFoundError: If one of the data files does not exist.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.load_data()
            >>> sorted(manager.apartments)
            ['apart-polanka']
        """
        self.apartments = Apartment.from_json_file(self.parameters.apartments_json_path)
        self.tenants = Tenant.from_json_file(self.parameters.tenants_json_path)
        self.transfers = Transfer.from_json_file(self.parameters.transfers_json_path)
        self.bills = Bill.from_json_file(self.parameters.bills_json_path)
        self.tenants_blacklist = TenantBlacklistEntry.from_json_file(
            self.parameters.tenants_blacklist_json_path
        )

    def load_additional_data(self):
        """Load additional data such as apartment events from JSON files.
        Replaces ``apartment_events`` with the file from ``apartment_events_json_path``.
        :raises FileNotFoundError: If the events file does not exist.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.load_additional_data()
            >>> len(manager.apartment_events)
            3
        """
        self.apartment_events = ApartmentEvent.from_json_file(
            self.parameters.apartment_events_json_path
        )

    def generate_apartment_events_report(
        self, apartment_key: str, only_unsolved: bool = True
    ) -> List[ApartmentEvent]:
        """Generate a report of apartment events for a given apartment key.
        :param only_unsolved: If ``True`` (default), solved events are skipped.
        :raises ValueError: If the apartment key does not exist.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.load_additional_data()
            >>> report = manager.generate_apartment_events_report("apart-polanka")
            >>> report[1].description
            'Uszkodzony zamek w drzwiach pokoju'
        """
        if apartment_key not in self.apartments:
            raise ValueError("Apartment key does not exist")
        return [
            event
            for event in self.apartment_events
            if event.apartment == apartment_key
            and (not event.solved or not only_unsolved)
        ]

    def check_tenants_apartment_keys(self) -> bool:
        """Check if all tenants have valid apartment keys that exist in the apartments data.
        :return: ``True`` if every tenant's apartment exists, otherwise ``False``.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.check_tenants_apartment_keys()
            True
        """
        for tenant in self.tenants.values():
            if tenant.apartment not in self.apartments:
                return False
        return True

    def get_apartment(self, apartment_key: str) -> Apartment | None:
        """Get an apartment by its key.
        :param apartment_key: Key of the apartment, e.g. ``"apart-polanka"``.
        :return: The apartment, or ``None`` if the key does not exist.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.get_apartment("apart-polanka").location
            'Polanka 3a'
            >>> manager.get_apartment("unknown") is None
            True
        """
        return self.apartments.get(apartment_key, None)

    def get_apartment_costs(
        self, apartment_key: str, year: int = None, month: int = None
    ) -> float | None:
        """Calculate the total costs for a given apartment, optionally filtered by year/month.
        :param year: Settlement year; ``None`` means all years (same for ``month``).
        :return: Sum of matching bills in PLN, or ``None`` for an unknown apartment.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.get_apartment_costs("apart-polanka", year=2025, month=1)
            910.0
            >>> manager.get_apartment_costs("apart-polanka")
            1010.0
        """
        if month is not None and (month < 1 or month > 12):
            raise ValueError("Month must be between 1 and 12")
        if apartment_key not in self.apartments:
            return None
        total_cost = 0.0
        for bill in self.bills:
            if (
                bill.apartment == apartment_key
                and (year is None or bill.settlement_year == year)
                and (month is None or bill.settlement_month == month)
            ):
                total_cost += bill.amount_pln
        return total_cost

    def get_settlement(
        self, apartment_key: str, year: int, month: int
    ) -> ApartmentSettlement | None:
        """Get the apartment settlement for a given apartment key, year, and month.
        :return: Settlement with the sum of bills as ``total_due_pln``, or ``None``
            for an unknown apartment.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> settlement = manager.get_settlement("apart-polanka", year=2025, month=1)
            >>> settlement.key, settlement.total_due_pln
            ('apart-polanka-2025-1', 910.0)
        """
        if month < 1 or month > 12:
            raise ValueError("Month must be between 1 and 12")
        if apartment_key not in self.apartments:
            return None
        total_cost = self.get_apartment_costs(apartment_key, year, month)
        if total_cost is None:
            return None

        return ApartmentSettlement(
            key=f"{apartment_key}-{year}-{month}",
            apartment=apartment_key,
            year=year,
            month=month,
            total_due_pln=total_cost,
        )

    def create_tenants_settlements(
        self, apartment_settlement: ApartmentSettlement
    ) -> List[TenantSettlement] | None:
        """Create tenant settlements based on the apartment settlement.
        :param apartment_settlement: Settlement from :meth:`get_settlement`.
        :return: One settlement per tenant with an equal share of the amount due.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> settlement = manager.get_settlement("apart-polanka", year=2025, month=1)
            >>> shares = manager.create_tenants_settlements(settlement)
            >>> shares[0].tenant, round(shares[0].total_due_pln, 2)
            ('Jan Nowak', 303.33)
        """
        if apartment_settlement.month < 1 or apartment_settlement.month > 12:
            raise ValueError("Month must be between 1 and 12")
        if apartment_settlement.apartment not in self.apartments:
            return None
        tenants_in_apartment = [
            tenant
            for tenant in self.tenants.values()
            if tenant.apartment == apartment_settlement.apartment
        ]
        if not tenants_in_apartment:
            return []

        return [
            TenantSettlement(
                tenant=tenant.name,
                apartment_settlement=apartment_settlement.key,
                month=apartment_settlement.month,
                year=apartment_settlement.year,
                total_due_pln=apartment_settlement.total_due_pln
                / len(tenants_in_apartment),
            )
            for tenant in tenants_in_apartment
        ]

    def get_debtors(self, apartment_key: str, year: int, month: int) -> List[str]:
        """Get a list of tenant names (debtors) for a given apartment key, year, and month.
        :param apartment_key: Key of an existing apartment, e.g. ``"apart-polanka"``.
        :return: Full names of tenants who paid less than their share.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.get_debtors("apart-polanka", year=2025, month=2)
            ['Jan Nowak', 'Adam Kowalski', 'Ewa Adamska']
        """
        if month < 1 or month > 12:
            raise ValueError("Month must be between 1 and 12")
        output = []
        settlement = self.get_settlement(apartment_key, year, month)
        tenant_settlements = self.create_tenants_settlements(settlement)

        for tenant_settlement in tenant_settlements:
            tenant_transfers = [
                transfer
                for transfer in self.transfers
                if self.tenants[transfer.tenant].name == tenant_settlement.tenant
                and transfer.settlement_year == year
                and transfer.settlement_month == month
            ]
            total_paid = sum(
                transfer.amount_pln
                for transfer in tenant_transfers
                if transfer.settlement_year == year
                and transfer.settlement_month == month
            )
            if total_paid < tenant_settlement.total_due_pln:
                output.append(tenant_settlement.tenant)
        return output

    def calculate_tax(self, year: int, month: int, tax_rate: float) -> float:
        """Calculate the tax amount based on the total income from transfers.
        :param tax_rate: Tax rate as a fraction, e.g. ``0.085`` for 8.5%.
        :return: Tax in PLN for the given period, rounded to whole złoty.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.calculate_tax(year=2025, month=1, tax_rate=0.085)
            638.0
        """
        total_income = sum(
            transfer.amount_pln
            for transfer in self.transfers
            if transfer.settlement_year == year and transfer.settlement_month == month
        )
        return round(total_income * tax_rate, 0)

    def check_deposits(self) -> float:
        """Check if the total deposits from tenants cover the total due amounts.
        :return: Deposits received minus deposits required, in PLN
            (negative if some deposits are missing).

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.check_deposits()
            -8700.0
        """
        total_deposits = 0.0
        total_due = 0.0
        for _, tenant in self.tenants.items():
            total_deposits += sum(
                transfer.amount_pln
                for transfer in self.transfers
                if self.tenants[transfer.tenant].name == tenant.name
                and transfer.type == "deposit"
            )
            total_due += tenant.deposit_pln

        return total_deposits - total_due

    def get_annual_balance(self, year: int) -> float:
        """Calculate the annual balance for a given year based on transfers and bills.
        :param year: Settlement year; transfers without one are skipped.
        :return: Total transfers minus total bills for the year, in PLN.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.get_annual_balance(year=2025)
            6490.0
        """
        total_income = sum(
            transfer.amount_pln
            for transfer in self.transfers
            if transfer.settlement_year == year
        )
        total_due = sum(
            bill.amount_pln for bill in self.bills if bill.settlement_year == year
        )
        return total_income - total_due

    def has_any_bills(self, apartment_key: str, year: int, month: int) -> bool:
        """Check if there are any bills for a given apartment key, year, and month.
        :return: ``True`` if at least one bill exists for that period.
        :raises ValueError: If the month is not 1-12 or the apartment does not exist.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.has_any_bills("apart-polanka", year=2025, month=3)
            False
        """
        if month < 1 or month > 12:
            raise ValueError("Month must be between 1 and 12")
        if apartment_key not in self.apartments:
            raise ValueError("Apartment key does not exist")
        return any(
            bill
            for bill in self.bills
            if bill.apartment == apartment_key
            and bill.settlement_year == year
            and bill.settlement_month == month
        )

    def check_transfers_amount_range(self) -> bool:
        """Check if all transfers have amounts within the specified range in parameters.
        :return: ``True`` if every amount is between ``-max_refund_pln`` and
            ``max_transfer_pln``, otherwise ``False``.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.check_transfers_amount_range()
            True
        """
        for transfer in self.transfers:
            if (
                transfer.amount_pln > self.parameters.max_transfer_pln
                or transfer.amount_pln < -self.parameters.max_refund_pln
            ):
                return False
        return True

    def check_tenant_blacklist(self, tenant_name: str) -> bool:
        """Check if a tenant is in the blacklist.
        :param tenant_name: Full name of the tenant (not the tenant key).
        :return: ``True`` if the name is on the blacklist, otherwise ``False``.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.check_tenant_blacklist("Jan Nowak")
            True
        """
        return any(
            entry for entry in self.tenants_blacklist if entry.tenant == tenant_name
        )

    def check_transfers_tenant(self) -> bool:
        """Check if all transfers are associated with valid tenants and their agreement dates.
        :return: ``True`` if every transfer has a known tenant and its settlement year
            is within the agreement years, otherwise ``False``.

        Example:
        ----
            >>> manager = Manager(Parameters())
            >>> manager.check_transfers_tenant()
            True
        """
        for transfer in self.transfers:
            if transfer.tenant not in self.tenants:
                return False
            if (
                transfer.settlement_year is not None
                and transfer.settlement_month is not None
            ):
                agreement_from = self.tenants[transfer.tenant].date_agreement_from
                agreement_from = datetime.strptime(agreement_from, "%Y-%m-%d").date()
                agreement_to = self.tenants[transfer.tenant].date_agreement_to
                agreement_to = datetime.strptime(agreement_to, "%Y-%m-%d").date()
                if (transfer.settlement_year < agreement_from.year) or (
                    transfer.settlement_year > agreement_to.year
                ):
                    return False

        return True
