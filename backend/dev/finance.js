// Decimal values arrive as strings. Preserve precision when formatting for display.
export function money(value) {
  const [whole, cents = ""] = String(value).split(".");
  const fraction = cents.padEnd(2, "0").replace(/(\d\d)0+$/, "$1");
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, " ") + "," + fraction + " $";
}

export function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function breakdown(title, rows) {
  const section = el("section", undefined, "panel");
  section.append(el("h2", title));
  const dl = el("dl");
  for (const [label, value] of rows) {
    dl.append(el("dt", label), el("dd", value));
  }
  section.append(dl);
  return section;
}

export function showFinances(view, send) {
  const fragment = document.createDocumentFragment();
  const result = view.result;
  const finance = result?.valuation ? result : view.finance;
  const pnl = finance?.pnl ?? result;
  const summary = el("section", undefined, "summary");
  for (const [label, value] of [
    ["Платящие клиенты", pnl.clients_at_end],
    ["Выручка", money(pnl.gross_revenue)],
    [result ? "Итоговый баланс" : "Текущий баланс", money(result?.balance_at_end ?? finance.balance_after_financing)],
    ...(result?.valuation ? [["Стоимость компании", money(result.valuation.value_dollars)]] : []),
  ]) {
    const tile = el("div");
    tile.append(el("span", label), el("strong", value));
    summary.append(tile);
  }
  fragment.append(summary);
  if (finance) fragment.append(breakdown("Клиенты", [
    ["На старте", pnl.clients_at_start], ["Удержанные", pnl.retained],
    ["Виральные", pnl.viral], ["Новые платящие", pnl.new_paying],
  ]));
  const costs = [
    ["Себестоимость", money(pnl.total_cogs)], ["Реклама", money(pnl.advertising_budget)],
  ];
  if (finance) costs.push(
    ["ФОТ разработки", money(pnl.development_payroll)], ["ФОТ маркетинга", money(pnl.marketing_payroll)],
    ["ФОТ поддержки", money(pnl.support_payroll)], ["Прочие бизнес-расходы", money(pnl.business_costs)],
  );
  costs.push(["Операционные расходы", money(pnl.operating_costs)], ["Операционный итог", money(pnl.operating_result)]);
  fragment.append(breakdown("Доходы и расходы", [["Стартовый баланс", money(pnl.balance_at_start)], ...costs]));
  if (finance) {
    fragment.append(breakdown("Финансирование", [
      ["Баланс до кредитов", money(finance.balance_after_operations)], ["Получено кредитов", money(finance.loan_proceeds)],
      ["Выплаты", money(finance.loan_repayments)], ["Остаток после финансирования", money(result?.balance_at_end ?? finance.balance_after_financing)],
    ]));
    const credits = el("section", undefined, "panel");
    credits.append(el("h2", "Кредиты"));
    if (!finance.loans.length) credits.append(el("p", "Кредитов пока нет."));
    const actions = view.available_actions;
    const addButton = (parent, label, action, fields = {}) => {
      const button = el("button", label);
      button.type = "button";
      button.addEventListener("click", () => send(action, fields));
      parent.append(button);
    };
    for (const loan of finance.loans) {
      const row = el("article", undefined, "loan");
      row.append(el("strong", money(loan.principal)), el("span", {
        open:"Открыт", overdue:"Просрочен", repaid:"Погашен",
      }[loan.status]), el("span", "Выдан в акте " + loan.issued_act + " · срок до конца акта " + loan.due_act));
      if (loan.repaid_at) row.append(el("span", "Выплачено " + money(loan.repayment_amount) + " в акте " + loan.repaid_act));
      if (loan.status !== "repaid" && actions.includes("repay_loan")) {
        if (BigInt(finance.balance_after_financing.split(".")[0]) >= 300n) addButton(row, "Погасить за 300 $", "repay_loan", {loan_id:loan.loan_id, use_interest_free_bonus:false});
        if (finance.interest_free_bonus_available && BigInt(finance.balance_after_financing.split(".")[0]) >= 250n) {
          addButton(row, "Применить карточку №10 · 250 $", "repay_loan", {loan_id:loan.loan_id, use_interest_free_bonus:true});
        }
      }
      credits.append(row);
    }
    if (actions.includes("take_loan")) addButton(credits, "Взять кредит 250 $", "take_loan");
    fragment.append(credits);
    if (actions.includes("close_act")) {
      const footer = el("div", undefined, "actions");
      addButton(footer, "Закрыть первый акт", "close_act");
      fragment.append(footer);
    }
  }
  if (result?.valuation) {
    const v = result.valuation;
    const pts = n => String(n).replace(".", ",");
    fragment.append(breakdown("Оценка компании", [
      ["Репутация", pts(v.reputation_points)], ["Группы по 50 клиентов", pts(v.client_points)],
      ["Денежный остаток", pts(v.balance_points)], ["Бонус раннего акта", pts(v.early_act_points)],
      ["Всего очков", pts(v.total_points)], ["Стоимость", money(v.value_dollars)],
    ]));
  }
  return fragment;
}
