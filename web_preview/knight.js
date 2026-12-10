/* Client-side guidance only; the shared engine validates every allocation. */
document.querySelectorAll("[data-allocation]").forEach(form=>{
  const inputs=[...form.querySelectorAll('input[type="number"]')];
  const total=form.querySelector("[data-total]");
  const update=()=>{
    const sum=inputs.reduce((n,i)=>n+(Number(i.value)||0),0);
    total.textContent=String(sum);
    const valid=sum===20 && inputs.every(i=>i.checkValidity());
    const button=form.querySelector('button[type="submit"]');
    button.disabled=!valid || form.querySelector("fieldset").disabled;
  };
  inputs.forEach(i=>i.addEventListener("input",update));
  update();
});
