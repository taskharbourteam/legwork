from groundwork.titles import norm_title as n, same_job as s
def test_titles():
    assert n("Store Manager - Full Time") == "store manager"
    assert n("Store Manager (Moncton, NB)") == "store manager"
    assert n("Software Engineer") == "software engineer"
    assert n("Health Information Professional 2 HP02 PCN 1001911") == "health information professional 2 hp02 pcn"
    assert s("Store Manager - FT","Walmart Canada","Store Manager","Walmart")
    assert not s("Assistant Store Manager","Walmart","Store Manager","Walmart")
    assert not s("Store Manager","Walmart","Store Manager","Sobeys")
    assert s("Customer Support Representative - Remote","KPMG Canada","Customer Support Representative","KPMG")
    assert not s("Customer Support","A","Customer Support Manager","A")
    assert not s("Customer Service Representative","A","Service Representative","A")
    
