/* Guidance only. Server validates all allocation and ownership. */
document.querySelectorAll("[data-horse-allocation]").forEach(form=>{
  const inputs=[...form.querySelectorAll('input[type="number"]')];
  const update=()=>{
    const sum=inputs.reduce((n,i)=>n+(Number(i.value)||0),0);
    form.querySelector("[data-total]").textContent=String(sum);
    form.querySelector('button[type="submit"]').disabled=sum!==24||!inputs.every(i=>i.checkValidity())||form.querySelector("fieldset").disabled;
  };
  inputs.forEach(i=>i.addEventListener("input",update));update();
});
