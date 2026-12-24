# Copyright 2017 Okia SPRL (https://okia.be)
# Copyright 2020 Manuel Calero - Tecnativa
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged("post_install", "-at_install")
class TestCreditControlPolicyLevel(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Partner 1"})
        cls.account = cls.env["account.account"].create(
            {
                "code": "400001",
                "name": "Test",
                "account_type": "asset_receivable",
                "reconcile": True,
            }
        )
        cls.partner.property_account_receivable_id = cls.account

    def test_check_credit_policy(self):
        """
        Test the constrains on res.partner
        First we try to assign an account and a policy with a wrong policy
        (this policy doesn't contains the account of the partner).
        After that we add the previous account in the policy and
        retry to assign this policy and this account on the partner
        """
        policy = self.env.ref("account_credit_control.credit_control_3_time")
        with self.assertRaises(ValidationError):
            self.partner.write({"credit_policy_id": policy.id})

        policy.write({"account_ids": [(6, 0, [self.account.id])]})
        self.partner.property_account_receivable_id = self.account.id
        self.partner.credit_policy_id = policy.id

    def _create_company_2_account(self):
        company_2 = self.env["res.company"].create({"name": "Company 2"})
        account_2 = (
            self.env["account.account"]
            .with_company(company_2)
            .create(
                {
                    "code": "400002",
                    "name": "Test company 2",
                    "account_type": "asset_receivable",
                    "reconcile": True,
                    "company_ids": [Command.set(company_2.ids)],
                }
            )
        )
        self.partner.with_company(company_2).property_account_receivable_id = account_2
        return company_2, account_2

    def test_check_credit_policy_other_company_account(self):
        company_2, account_2 = self._create_company_2_account()
        policy = self.env["credit.control.policy"].create(
            {
                "name": "Policy company 1",
                "company_id": self.env.company.id,
                "account_ids": [Command.set(self.account.ids)],
            }
        )
        contact = self.env["res.partner"].create(
            {
                "name": "Contact 1",
                "property_account_receivable_id": self.account.id,
                "credit_policy_id": policy.id,
            }
        )
        contact.parent_id = self.partner
        self.assertEqual(contact.credit_policy_id, policy)
        self.assertEqual(contact.property_account_receivable_id, self.account)
        self.assertEqual(
            contact.with_company(company_2).property_account_receivable_id, account_2
        )

    def test_check_credit_policy_from_other_company(self):
        company_2, account_2 = self._create_company_2_account()
        policy = self.env["credit.control.policy"].create(
            {
                "name": "Policy company 1",
                "company_id": self.env.company.id,
                "account_ids": [Command.set(account_2.ids)],
            }
        )
        with self.assertRaises(ValidationError):
            self.partner.with_company(company_2).credit_policy_id = policy

    def test_search_credit_policy(self):
        """
        Test the search of the credit policy
        First we try to search a policy without account
        After that we add the account in the policy and
        retry to search the policy
        """
        Policy = self.env["credit.control.policy"].with_context(
            account_receivable_partner_id=self.partner.id
        )
        policy = self.env.ref("account_credit_control.credit_control_3_time")
        self.assertFalse(policy.account_ids)
        domain = [("display_name", "=", "3 time policy")]
        policy_find = Policy.search(domain)
        self.assertFalse(policy_find)
        # Add the account to the policy
        policy.write({"account_ids": [(6, 0, [self.account.id])]})
        policy_find = Policy.search(domain)
        self.assertEqual(len(policy_find), 1)
        self.assertEqual(policy_find, policy)
