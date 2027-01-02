#!/usr/bin/env python3
import os,socket,sys,json,hashlib,pathlib,sqlite3,subprocess,tempfile,pwd,grp,zlib,base64,stat,time,fcntl,shutil,re
PAYLOAD=json.loads(zlib.decompress(base64.b85decode('c-pmn+j84Tmf)|TT(bsHf*?w+>6)er*3uGfb4wyMBwcouq(OiLD8T{&6cW_Mmx+n}fsNSM_x**5iP(tUedzfG_b=?1?73tD36Qc~)7@QNA})!OCr_Sxp3HjxNCas(%kJF#{!!O>bWZ;aQc(s;Vg$x@RHRX|9i@w`m`9;eL_xTnrOCaqh?7X%i!xdoTSl5~r%`#E71uj(8Qn#51K!OM#w;j`I4a!pbR7M*ii=1X$8oy4Gm>~FqWL^q=B_c!jJ$|%f-*AFU>S)#m`9Gm;6tM<f>gv&S{kb~E*&E)jAgch+cb*8D0CU=^E6)OSy3AE@;--N0%06F^2S}2apD+JQKT7sFB~IJf)d8Gq+ZU`c@hX=^oq;FWo{k1ld@RN%T*EC-SgCd|M`nJN<!g#XO<Zhm!@;*&iz%KmbPP=S<d(JHVn$u(hur3fB3$BJZn6@I8RS{lb`xWe*Yi6AI{U>@$u-j*SY&)u~>BAf9Gi!EsXwnJRDi6-7O-(DK$EG@apgJz45_FxlPPdW+{Y$x^wT)Jv=%-wuV_6IV%zQG=6VdtRlN=r5c&qe2C25GavlImCazhap?jzh{WER8rPG(i~Y4`Fz?vR!$vn*9Qye>JjpUXw9S&6$VXOa!Jl6Rg`YR!Z~RQ}4{%!VtXL(HAB3R~{2AQ0x?v2RdPHh|t4DBgIvNb8{jtSdV>gj%f&U^pNfv|~k!XUYW?vp#lth7uz5<?VsX!vDFuZs{JmluZyiBYo|KRL89sI}s#_M#8AQq7^n)HhzD?nZ@qmo(0vK@0c@`wG`{^@w|^Td>FGcWJFHcwc@?RM2&nxX98N#J7;@OT+<59XwQcsM#a^#{YjRKZNW4qqVu1F0>XcxS%MX%tR`UwVX<+wUD7_9srk8YuLh2Z^X;n_z)X%YcheoT_K5rS~O1qdwgzoo8WW*>?Rgj%T&}v7_}NA1fp_j`P*<r{U=J(4YJ=IRx_f<`#BfH-WGksGk9gd6Emi+qEsAfQ=o&uMrC(D-y(rV9Z86!34>Bm}f1R3x`z?k<xZxK+Y~ghW8Au<G^Ke)J4r7o2PL6>bNh*wPnJEC=095NtbSUyL?v`_Zt1aB{LC}SNN&14DO9tWMp}if?WbtZrm1e8K;+^^TA4$ah8&$08O6G>DJXjjr`Nz^rZpD4+vB&VdiVohA;)(FM~KW@~BwGWr=2{`W$<c+yDf)1m$a3Xa=IxbavSyL}^f(&Yo?z7yv(ABmsYu33ueb9*>5{zc_R~K6*XotHW`>H|5Le_|@=`FMFq_{ozp?Ch-99zd}ixF~H2Jtc!!4(jU7P1NDXHDU9tFtCb*4AlyL-lLThd1Z+-DpAU}vCTM~+)`r&IFCqes@L#>B8OYwXXPOd=J)S`|b&;{CuGGaJzONtRHT0HIgH@Wu>9za;7)3<f!avnL_OZMU<AVR<^CjNVxAIGIzoc9F3s08UX%_NdxSL-s;clV-z*BVrW4Ow0Q@qEYM8Bht;rGd&d;k}Tx>%ve@Lypp_!mB)ixjU!RNmoy7)f=tsIGu%vzti1*KZd34SP>3{b$d}<D0DXiwx8SPJ>?-5l9()<8!-(z{l`2&(cMF2^Z>l9?!2CrZ1RRV0;7!Zb6b(sQ|ML3JCnd8})-Dfmx5#4>^kfI*sO~F^fSilNj8;)ClJDC@<yD_p)^!z-);q4a<yvmg16s@uC3u^#%OKnZGJPH6VJcyuJmOGAioZBD%yb3nK@Qa~^?9n$062{F|kZx+S^+8ik9{2Z30G@)|q!MSPip2Dy%52qpi$q@P*702lfmEGP=750|9=!Pv^{8Bysr$g`Ax7U;^wCD1$sZ46$vb`yfJE+cjK+bSyqgsd)nKxz?yx{nw4WMJ#NWl+EjMN2@KL<<;9M8zUlB{&kA?%BP61=<iTKuJ!xUuN|akWE+Q2^ej=sRl{9K$npScPlGgsTlR%GI`=m$CQ%{SIh};p~Mv~m4L#flufv*WWAxF$RI>_^JFDr;Hx0KiA7f28;FW9fTA#gA^7nz5*PR~a*YWxVkldH3DJSgh$?JL&=?3~wgO2FQiwBdkSl;<U@D9-7T08KAg<7iFbv&XAYfDJy<JV~?V&Ab7|OO=hxXR~lJPtq^^TPP1H1t;bKl+I&k-zcC1VC~7dTJ=n%qPdkmIs)fW9?)80>+OTjnJMP9UnmWq=Wd0pwajoF{P5c_xAxFdmv<VeA0qL0Uj=jH73UNP}ElWu*cLB!mg$i3XDL+(X#KlnnHl!9Wt*M|U84C`Q1UHxw`up*W^v01&MG20R!&kpu|h1Y$IBZ!e_30D=W~HJL4w+1+%KU^xqeE?80Ib_<;jqQQ;{sLY~m+0J$}oBTnu#GUL9osMlgI&9(rpUwWm@Pk!(wLQ=BdpDdZ_-N-_z=+v(IP_p0QEX+mzGd;zKjtUvUn8;CK9`|;^*s~Y<sVDl^`3+C-Jd%0b}~Br$)8MtHYaPy#CN_D_AfwuH5|P897H*<O3^rr6m<zrv*rUe-9+|l7pb-GpTvT~<a8ccg@e&Ll4_o0ATUL%b(BE+t3Z(FQ-IRKRwjhtvVE($VnsK|VftAKYE3{%p$(G(6Q(Aj^}qn)2n<%pVMmSG2wmjOX@7j8u7@Lt6724#uD8rCJJu4WT}N4}`9?J}n2e5l)4^!y4@Xmo;6^|9j{p*AVE1hnr<VFy!TZ+uIV!-wfJB4*un%nn3$&rA2~jzO;MPc4zKzQ(LyAY6CqeOpbRcCG-G-W6xCqn&%{b%s<`*yr20HSe_rOQ3G-WvRq~dU;PO>&jryB_L1uT2ZJODErc|~SA@IcRiAh(4x7j4(7j8HWn_YbGWE_}TJH|7cgEUTrVp?SqMj~wICT_Wy$Fvno58hN+gDvZlI2FdU55(6buTt(<7&A}MXufWm-IZ&9gW?B}Gw2|aAj&`P3s957m#KM?INwV|i<k+}`fT@u25dsGn<QnKMqU8+w#ek@K3d9ntWmJ$&I8Q;NgF|o$p^z~`9Ak8!mQfg^Ls8>Non+v>f^YWh9)xu;qVyE<Mh3y7fp&&42OL|uyEt>+#W}uHIl0#g?u3VL#hELi+T9#loIj8OlModl-3mdMy*Uy?zTyuQsr)(E&~%l1{L-y3c+L0nb?YN)>`CO^U*r5a{?bz|OCiG)ORN@)_zpszDyg?NPP_h0_GpPHS=deS&{P_}b+c9Jv_aWj^=e&tVHn?SkDNQI`=?RRLkCAksyHa-_{+H#^gRl6m8&FD^(X<0pU|U+F|UBGW4@*(Njuh`N;Di$cJ@Za@aA~(#-ALHd(*?0es6sEa`1ECANEfApeX+F)nHs}iDr7mAeyn82Z~hnqfo_^*G-VDfS9e(H||<wXxwSt$}XGCw3*<}XW&bSl5g3i@lo2cA}H>C1m!6fY&3m<#k~frZ{%%Ha=7kXJ|KazN3W8|*HX_|_WrF45ezu-XJ&8LyzqASo@kGr;Um-Q?S8js!ecou!q+lC{r5lr*H3@?^S^xh)2IJq+VXqz)BmI=|MuyB!SDb5^slC5=AaC`T7gi<A^?=}g}q<YxS>bxD@Dk!83bxd7*x?f*d<o*5O30;MFV&BRt|w%oHa4OXaag@0FqJA9I+``1}WIFB}B5@%PcLglKbsE2~zj1K(n&*oiVP`TKF7i=xs!f_dbXcS*Ua#gMC;4#=@Y)7J!M$c#h$7R)oSezS}uZEz35%r^b84!-O~qBB~;WC~hAgKwL`Tg_lOR#z~L^W$`&0kkWuL#o-BJ=iPZvk!`^Y+<7ocgpppFk00;+)A@P${`-&HR_APY`;QkNcF#K7dl&ZK?YJm^*4-MsBjABAgTtRa^-}|T{Fuo(TrFq7?y-1|@p5D#P&W?>(2;jr=5%+j+v&jne+8HM@naksHfX<c%M84a3H5E+u1I3gOC4voV*^fiZM=JwC~0G!5+Z<k8zaQ^?y1)yFblB26f<!O20SsV2yX57GRIDxq!357W&!mkHhlb8b_v(mX*NSvfKI>Z(IQ1G=$Bwt$_adLiy@y~J2w|-!AJC+3p`iEk>KXgLp{ybHDIlc*1EB6#0$dI(gG+7EyXf-B|Z4q7-Mvo10~}Ug)dTLgl@j6rk~%~D#BeQ$$mph2)qkUJT<H)<_Ft8;8&o-*IsoiI8Ai0-Or@(@yfZ5?wt^P-<zmOegy0_QLpEKUV0w(ps-${-i*^ItXlzSoE>az+S*XoT7;{pYQVTy?+H0<{n2*eeUl)~&YI(!2jXf>0?z|v;s4sf?d-5i2%5uS&lq7YBh(SfjRc4ADi+|U<=}`IL&^kz9Y<{no@9pKR=_Crj#?M4a?0b2)l8Ie2`)FL4*(HXYK$gDhym%aojkY)z(scJt}%n8{Q-Z})rj=~LHcSaAOgv1nK~F0Bu%0q5RYFUxMffPQ`Ix2o+GdW7n^?Lc|^De=KuF`(T5Ls^P|^!2po{|73gZ77MZSz?tn}*ylsSxDRJN)^oPMN#b5;TsF;IrgIz(oE>}t5R?vFJG8W)|UG7kRXAxrnK!n#aWiz1fGNK8Y0Rse>0(ut}nX8WxzwwBkOr8^BmIIgB&&1c$3_N;M8@kkA`0krpYkv6fO<QeZ3;XjlW=s1p0u>vZjxJSAiINCOtNj^0PA%*M`ssd74#CAro@23r1%l!fPMV#73l=0&+b{>h-xL&34ufp)q9`*=x>lT15X;%9tvmpScLC^N7w&7K%8wLBeWQAW%QMzO4yhWQBo}TB@!2W_^$)NrN-uC-wPwBNm;(o{$bkQfTlCFm0PY$@CI->HiNQ)Oifl>jDI&1D$d2T`7)O)`sUUISNe#i>-L7~!n8gs+-(#qWQ-OJt0KAdQV15sp14ltDT=Or+#K7MI6aAqfT_$#oc)<^1-Bo!7o_HCc2Zw27>=lia@uEL%urRG30O<-B0er(0eEhh&t>#&KW}>~VxMLU$Exxh11=yzMeOI$<nsU&st3<;-kQZH^(FZKbdu7>?A((OT3bQPz!VieGEbd!6HFUGDzEiAUROaPlLmv{KhMuxWuIm;}*+FlSI^Jy27$*rvGh!I3R>*T-Fjd(`5oX3;7vipb(ZI)$@{7>)Sv$Z7T}#Qs0nS8M;Z;Gdp};uWAZ(qq-a5(ZIZ!Hug;3qqxS0R%U;c;L)#xNAiWN&2RDrx~DJa!tQ_GZD2##Kw-FlT*YqxAY`|^XdOk8|Fg^>C=u9QQ}6{XuRo&iNM%>EUy=$btd2Rp;;CKK^2F2uFz+($vtMSTeLnwt(uTG!m$4k5%XO$WNK@4#1C5a?-k8Wg2K#OwyogHiRay{EZwff}I&-t(PH(YEJZ+Xt@BO>*Gq+nI=jX>Xa^<`&%(7WxA~L)w=neW+m{db(~><*ugJH9+a?>Vd%i9XhzLribhV-=Tk5-Pv2aP6t9v#_sOnpkV_xps?aBwDM3Hfz1<#&T$@sn-MKQch_!m9=bD76rnh9QQg`Py)3g$&NL6ah%n873MQnUCqO;?7W^#n;ltSl%wU|9sJ6VPHE?NvY!|#Ze8cy;yWN~-d|Stm2p^^Tl!njlQ?s+GC+;Eio}PsobSJ!Mbr6Wr!mF5HS4cq^#z^cS@j6a@a|B}8aiq^9!?0FR6p$9C$mk4|9fcMbuE+|Y&{=TdoXsw5?`hytfl+jrEy2)5*37o;mNpaMJp!8(UzrYgWuC@{x|X4aKUOnGv-;r!eDJh>R%RbQXp=@^(6wztPhdDJVKJ0Dx3#rj4|>bvF;$JgaGoNh;)ZSTN}y$pk{}mRxQ)X~!=M0n^1kvIjREHBq^Sok(Lj;)77nhq5;XAD5FAdmL6b*(VBB8e>i-P@z-33L_98S;`1w2m7i(?`W4<a1tP-WKtvRlTga!u|EYS8oR#ZUP%(p@VbQRpFz=D>25%pEHU1sbfGd(!vj=nC%F*i)v<|IZpaTulZh`f9bF|Tb0OogZ3JbtXMo_aKs^@AThAmo9%>ms-6^A1qtCw7BFw>&-k>q0XI1Q%WSC2QB^AvD6mkG0;AY|xN@q)Wf@v@S0T@T+Kv0jmw}F?~LZV7eoB%{xKK4Gu^Y4h}l@R*kI#y{p%7*?N1l(!9q8$5kF5#VxE54UqoJ6mwq&mab9!qIgOK%Q~8*<&J%D7Eu;>0+qA3O0Pi?q-tdv2M<g`@u(KDpn|9jzNaZi8IC>eXl~V_skiDk>+f6|0s4o{$7Ihyu2l^54d)DM6h7a4M@tvLEK{i-cO6hq!RH|dn<0H{*w^>?24~Z$zEx^ci>9U4&0|j{jTS`|y#q$AGFXlZR-7us;?%harxAraRdD1m2S^vLjtsdr2Hot+a{_;xpMuMV`DkG`Z#}@S1?3iejO?}v#pZ`@@b08axt?(NaEdI?P(Ip}bHmJRjtdxm!HW@%WxfezP8~xmvF0fXG3J(PN-knyXj1ipwigg}Xz3$J?^zMbr|shRK$K2V<>RqH-pa0>rMRq;^1OtSU2j?~!FKA~jMkK#42TT|*`XC}34_22cTUj<G_XBy*D-s;!<VD6e=?Yy&|*uYc2zB^fHMq?1CSNm-Ks+#kR?<v8R$%jgsHF3P!b>iIOolUn=qS0;By+p;Y60B2+wqkulsnpX;y_NBSfF9`qy=6_D%<CO{p3KuFC-;gQNa%>SNvbi!m)%dwFnAMct_KOYpX%OJ1D)@PX6}<Nv!qBSb&Xu?KFQMOM%@6Tt>7OsqWWkIiZoq?CDb7?`bb1uinGDK`Hj^o6dlh_(ju*B=VP_dG!p<xdVrr+u@@r7(zkRXL3AYMu<z`BheU=Z|3OR|wqwZ50*wlPHOh6?#cxnP<pe+YqT;m=xFa16;LEbMNVU6x1~VVwfyLN4;s^e?A(Y_$*Bdu{;x=a2XldexKb%kSGd?%ti)DW^xPLbUF@vtWObr_tfi<y);#H>zSB55oh$a3!hx@du`1j!9hyMrYcj>ztHh-&{Y#<#$Ntxoj(Gt`=!bKQc7&Y_X8A*BlJDBRGD;c_Rk+_h?-R?%Q3Kx^k~>+#2j>tg;WvNUc`C1UoE@@93`&6xXq&4NmZc0mq@7~TK8N6ai3ycY?`fv0j!7VB*}5$O)h02MRG5F4y@UX3J(Q}=e?c^%A%=>koYr()Lb&ekNoH<vH$~XZ~?zmZ1CfbYON*~Af55EE`JTvd(s;WaWQ>xI&DlXH0^TRi!If!A&NN&io5gh66L{-x7XSGp|jiB+b;IbA3d$GKt-^nVIT{^ax79TQm-&A*~|I4*y4_?gYNmcyYpd(?TFa157<fA#zZ5$dMj+}{QThTpUxj$d}klP7x3|Sb)U9bjmUv6AWU7&QcHFzE7^=?cX_sZv1KjK_F$-wgJr%?9<MeI6K5XZ^BxKFV6B0@Wu8AWx0Yv5E}WMBOi2x#_Q!+Kk$>1beEAvOB+~-x%Bhv)7U0wg3Xt>g%Swp&VO^_$lg`;S3;C&~i)`Sd3hR^pbUZlxY6ZaVOXVNyxylb8w0u`}Q|I(_*P6$RSYZ_$Fq`)!wbIV2)FCz@qJdITk@n~e^?U7N^DtT@nAEyu9Px5FX#{E7$hQN(4=9T%45ltFz(mQyu+Ybgs1}#pJq3vDeT+MmU_Nn;6pKHA7J_${RLl98m$9WL2{tN`Mz^3w_Gh1Kc0{gD#Q~}sf_HA9pa$L9MdKOHHeEXBk2u^W7F>Eymu_(YaWN)vmTu_4EoZrHpdb^n+5Y|4u*YA<3-#*mQm*0YE4&XfMkCd`&LkRtG;#zoQQ<vAi2d~e*G&KTvHF}tx4&rI%|*`T=S}Hfkq)wr9El1rZ6!uzom)aw8Jgf?i};G{!%UfmZ)s_#nI>p1Z{m)zFkUQhrE^|n0=IbG#3VefF~FRTf)qwcJi{VMu*MMkFTlv(m(eyz*fw4m?LtUOVkMa7zc+5MAU2Ld1&eAxIVB~R!|M_pS~3-@JeM$J{LEP>AY8VDk3sC*bqjzIrnm}lveqg{wJ5UptMRP&YoFJ}>K$%!gVwg({EZd*tC`&H0-e1Qk*Lx<&9GEtt76Wnme~rBrM&?dPH}Z_fb+i1rL6{*)l$Xh3f>$&1HeaE7CIb(+p|h3lwGb$cBN=Bkhhx@PUSzzrMP$82CI)nJK%jQXrrHSV0aKxNArR<8pwKI+TQILNp^WjTLWoh&n%c<pQp6)h<h1eu2repDcs68IAgRGOTJR~00aKMqivMb@Ty!U919hy?aS%O@hLr#ZB|8syELekY6Q=)rrLpD+F64ayphzQcK&Z7sYWR$>O7Sral@E4V_51Qe6s1_uy+i?LY2)P4h1*j;U?f4a9QBRcr=>wb8{!l%bnoe_AGc8Z6lRY%D93rPRqBvi6@)AwY&5{7L|ME7LwZySIb;j@Y;z|0YR4^h<P0Iu385Z-?+O;aM850NLJ!X6;N}WPkVzffgWziOyJ{(a}zW;+Is7mC;gMr_!s~1cr@&T?^bUE5TH|mD8eIbX>$!yLX=^gRwd!Ss<!l0b4u2ly<bsc{G(?ODel|^#SYAzBGnF(iYmqHjS1Jz4aGqU2(aB!SPvJwUQ?|qNzk=Rv6Dd2v8tXigYc`bUBX{Z0GKv^r$M{n%GXS|QF;?YaB+5h;oYdx-K0WG>d?BGHqHz0!R;y!em3bJj{8&pr~WVaIZK^eX4g^bUxEMdWbffmN3VzdvEPSS;uuRcQ7fTR0yd=T_uDio{xc|_Wu8RfjnER0`7j;>uoTGH2#Tib_V!jyms_kJ{u1y<q7Hh;6E%#Q3NRjWw1A_xv1Sk}CaOpaSPAup%f(Ap2dBV79JFl~6(E?eIHavbZY+G<(qnfwLs<W!avx8#e3j7tS1N$ulQN{1J$j~sR;eUlx~aBP+hYZ7YU{>Zu*x!+U#azxSg6g8F7E})bJp5&y97Cyms!=Al)3ac@O^uGg(MWjWq<j83m7IoF|qcz3lmEa*z|3iTkEX1yH`PD3O%0VNIlwvsyIo8N(wvfqun#$@1m_(<#o;l9yMy{`9-}O<aFG7anhqL4nCD(c&w$W#2H{u8|b|E5APAfH>9UEEd{iii7Z*sg73$=Hh)RWT)r9!+TvLNYWO?Q`@;F|yX#xLup9g64--5OAgf##w$J-Au}o+SwUQDS`UZK?*hG&W7oQM=RXMmECUA=bRh83LLE1_07+foao=wU{HMrL=WzS37_m4^)1a%>D8oL}x>re%`pR}T5Yli?2_soQ;1c~N4Y5o1YJ?AYtwOW7u#I{QL=WE6NUz#Dwb4@|=n$s)WXg2Vt{&?6w_N(nrlE2f!QwRH0`(otB>bxIqAE->Ou<1vO(|dI^K;_<o?YuW}p-q_Gv~Wlud8YzAFhQ3N`bS`@)NVrk5zV@<_ERHG_1Cy{%m-H2lnuP5eO$N=6I$SG`-*VzPFeoZ=`ZF-yRq9q+gruY_03ilE%ucY(%6c{yBD11o{>|~?9WY|Mnt0VAAG%;ciNjw_Knx0@lTVNeXxvgPL6$vCJtiX7>x%n2E*R54_?~gE2ii^IKw_3r{KQ^|E)hUo8A&jnP!Wa^IU&{LRVTg3aK#U9@P&czyId&n4M=@JTFN;?-d{wqVW2=tBbEZrKw6s@~%T=SU`R9X1=OK_uD$sQYUh_l;lv!Q>ioh{WpUNW;sO;vl?-f009hX2Kc%{E#(uX^n*MY!Fu#K6kK=@u%few5-KaL_a!S(Xs)p-xc-?cEx>hTtSi9%Vz;=bff6gc<Qswoxz7>S?4GR~IU>#d$MWPT+(oWpG2mGogeSNBD*ni3kxwZ#(C}upIo)TPo86A4x|Qcca4^w$MF(^Us`2zX*$+Sb;C$zR%iu4<O*^QlvGLfbw<(i%*m#T_(NdA<Cuisl2PJnZd*B~uktIoX>&s&=ggh&!wL6ygvs$<hXqc7HvE+ojbO-KwM<7_3ExM;iYL{Mfcddvv9ActV?`)lT7uCTq4TVdg0%Ah73WB2rxkr}R&oQei2I4V`CK%UKdH<7bI<?usKlb|8tZKg7^VFnXCA5cBlme`mgMt;r?#Q^c)JP`|6B)z^JG_4rC$J2zBcuPut#;>AP>-C_)nfSPN5+;R>hla#34=V~AuIHvS-IO%<LJdaE#;Q1xx|$Y|4;#9JMvMDwq;3Cz<S!Qw?X=J`hiD)UAnGW9q<05Y|d{`^63~OKC-8=36NmYe(olF<UAOf(zT6*xl0z*GhI5gf#BvCqT{L_|9D=5G`w*uau=&4S<)WO!aVD2|1sEJT)cm>_tA8!?`h?GT^e!U|N2uB-3{VENXpZua07HM!{Spsl8CatYV$KkNkrwgKcXalGapN=>eCK}qvs>-Sgs91zb5k=FkcsDncDIR#S2e=$zgY+fzz?Kb~l4vABUtlZYQrf)5Xx={HpQQ5FggY8>Ji>n+1?r-vaHK<t^^ba+qe8iDNwBp#NrrI+l!@391#QqZ`Z}beDE;F<@sA?(lYg=-S?_isjJ)3X-{FKE&~S8VfVMvw>#z-#`*Jut=7B7SZOP8^p0cXt$G>8@I?ds9nYPWQ;34Bl9!0F7ou5TKA&|C#Rz^mRL-tz2oEl5gxT=Hjf~oV@Vp1C`=aM*%wjs`8&VjCOo%D&}o!KCXvF7Ah4FWu0fMDJMwHG=Td8U8x_~@qSd8a?d%tInsIvCS5IYlndhE7KLswoE*qiKn4Mxy<e9IA{Wqum!)YH^B8Nu<%E})N>LQRlmxUK+5FU+AdoQp7cpUvxbZ#e&08GKgkF@ZQWM8LOu?qpPc`}$x2E!NHe7tzo8z0qcp$v?89m($=J);BNu&!f6NbQ(-qRR^(T<j@kydH{pn$wTr4*04V-Xx$B@H{F)e^n$t#ATT2E9lTXVd0S~l*#g?3XxF^eph7fPyJsewhUu9*zgfGvy1d`v}_Y5P9eUT{4$)r>`w=WjIoS@YKMr_CxHKw!=z#(ozn>-<r4?fUsSl5-Fhm)?ZS<va@_8!oFl7bT%WIk$W<JAt<1;yBOqRXJT(Tx>4=V(5*F52CJrhI>f2H7w|^A~FxbKm!eyK~yjR-6Y6_oy7GJe=*qaIcpmbJwC@*c}=ic$F{=_<P@Sj~en-Z>Y0nutF6gTCF{=wcd*K&-`+NNvc)4#*Tzkd2R!-CsCefsxL|NGDX4ZKD3XfWwLLpIT-2grv1+O`X#T^8AG9BxVxEg{rt5i76kxv-FMejGZ217UrnIJz?nNbg+RoO!0aGiZV+WFeS<u;LLY$Zp$;?Jnx1<l2;}vrCNU<I#!CJpgOdA!x5(_Q!or%HWY*Frvi2ECS#(^Zb#1)`_M-+SxFDlua1bKtUz>xDFTHYGd66BGX9iW}0oDEtmBfWN3fMMB^f<_zWKBkB(rV(>@PVBexu+#Kk)>K+PGF^v3bvr@qn9P5;S62GjBS+srRa-RZdheDG#VpJ^QA#d^OrP57U-yq}CfmmL4%pC0#ytmc|_4J$@*fiI7+CKV+U-2O%jE~ug01MUe$Q^qAW8<eqp<N9>kgzww61M7L1Bi}Kb;9O9HN<EMJWP~T9SL4H~bcCXWY9VXyVjpuro_ST4x#;e!r~1KBL5BquHKqc5zE?a$tCal6m1ftc^Q8lt4-0|&px`}9J>pnJ7t@J6ZD7$>O01Fl(0ZY#=$Sh~9#@q|n5i<IxySu9Ev)e7uKLVr_O@<_@mME}(^taBg+b5T>vXURYuJ0yKfx8D7yYR^Lbcg+V+bp>lW6kTs?MH4d~7<z7d=2-ym%*JL&kZXS5a3TXNb}bX5HFEh~_A}8}p@#Z|Y((zfl^hkc#edI#SM4n5nGhO%!5@mG}O-d(&8#WBsVUQ_FL7LT+RI&BV{QO_f`J%R8|7Bl1${eP?%r^Ux46$-Uq_5K=yVW_BwC@%%$D*X$ZpPtiF@v8GWqUoGpGvcBI!ALA`nJ{EYQBdFg<_ySBD_)=FHKtz<i-A?CwJQ}=iy6a<oOqYUZ81!3QqZitd!0=$_$?nINYbBeh(}NxJzx0OSg2_SR@nDnQ&;2!z3_hb;utw{_5VYK&K8_2IG?Lq(0%z7x+yR7Gb8xfl{n?B!XS&J@+&s%Ib1sU7=}@i!+O0oR?KT$yx4-;st979S;HZjGp#cQGbj%SrY-6Rto)7xRM-%_>WpDVRdB6}Bpm=B3wN?)TvdqER^~E;;4}LD{)(`O*cgDRSr%7stz&OnAK>#Rmu}g%^hL?EErmR~ryEw1>kalSKSTE*l?_rQ~gCs~Wk5s!yU$=zsHhsZw4h!7Z5QV3~JrY*vFdl00aRaeyJR1aNtEmX=kH%8$;QjM)fAX^5U^c4B0Y$>4;i^P@Q{<zn$2ldjnJ-`@N-;R*2GOr}K$siG^U&at6=dg*Iqpw;gJTUG#zHzYkTRUG1|v04XT|&e<3nn$vkRK;D;Q0RG4dFd+;wFyXAcqQ;;hn>7j$d@1VsKW=_XJz6}M6CGQNW6_}Zw@f)5`a4JkFBH}*>)GRTq?ffk6TuN9xEAPe_2F`ENV$zyOse)(~oSFozb!atk1#QfTlW*Q1Y;Ueq5eEY)J0<22rTOVkMGb3*2K^y|!RXfL|iN_Kq6f4P!Egp;)?3Q^Z`l-i*7cZx#Mkii2^2o>dEcF_!qYBUYYsc&z;}RgQ@(qWSg=pwe@KZfvjx~ql0D}n+8_cqx2+eiR=J#NOaIhe8^77fJH$FmarsLk>R7VDn%J%9lF)G`#?&#W--}A{+(mgb?h$=VZtJ+&@Q|@d5QlIjPsAN8%*V`buwh#xqRcZvGHN1W<!5u{l&h4c#^NoKm+TIvb1x0Ehcuz{5`+5Fq$N}aCl|;CC3vt%D*k8CI$|jaB`j|DT4(P3x`UTteI$FS6h!)zp&1i0+ZG%w4!l9hd&OK|Eh4<ds;=;lGdVYMFW_$`TNPkVmO<@MDJljqxHZR(z;;cmzxqZ)*@sYbqZ;K$OED&;8HB}HI$o`N6{UAxqiw3h{4XRfSm+yVf)cK8Qib9ye+rSNLJ=pv6tBnme!{20%)b>Q*zf7_jt}y%P^|j}vT6C$~W02wdpt*e9(s>i$A)&I-y!iZk#_kI+t~S1ROtAPz$KVJY9*-uk#{G@*m?a_AQNl0x#aBV-wefdaxH#GrfuKr?^LeB#o~XX@wDIn@;Cb3Obm~9Qi6?iNAQyJ4tSyz~yQrL-3PjbzfEw1Cuv0Gw+&+kS{itL*t(R5xzH-W?2Buf`e#?8}r<>Kr?^np4x29m%on|_sMYGG?jq0LS;5!mDb_)7}$i%f2`l<EuP~O%E+LJ1IXl+6(p4xwS7A5iPV{10}5Ym2D8E4Q=&w5ATeI51nq3hGLaU%BrYJ~Y(i}?E|`AhbbPTY?#uS!9SQ}0csu|9&|iJI=?niZt9AAj=zFA~kZ-jPRN0~5LI_x?QSzy8~CAR&)uAvV*9S^7}csxdBT=Wd>ZcB(~B2oYtUboQJlohQ!son83%iH)1KN5fxEMz1C+vZBJDNjt1p*%qB*6#p~1S~6Q#Nj1Zxmq6mzvQo<2LJ8P1_YDnBRrAG#QNSktc=UQgcc<gg(JOX8HWo|Ch0td(@M=*^KWTkY;D1@pJ9|%sYi5_yl?zv$uWOT2<Ww7<%<e)y!405zhrem|kvCe=IrM5X0WN427+#b!3sp$<0z8_t?Z5A;kp7`4ix;2dndO)`LcI^Me3iuo&jnX^eL51`?4sLa0meSP1goVI^!QC-t@(kGqgT?~8&_|8+rM_U|LC8eZwK4&F1AdEA=&kRHVSA%Bm`Q}??<g3I=YKXYwro3Z~pQB14xtIrv')).decode())
ROOT=pathlib.Path('/opt/az-baze-auth')
SERVICE='az-baze-auth.service'
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def status():return subprocess.run(['systemctl','is-active','--quiet',SERVICE]).returncode==0
def health():
    import http.client
    for _ in range(25):
        c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
        try:
            if status():
                c.request('GET','/health',headers={'Host':'az-baze.ru'})
                if c.getresponse().status==200:return
        except (OSError,http.client.HTTPException):pass
        finally:c.close()
        time.sleep(1)
    raise RuntimeError('AZ_HEALTH_FAILED')
def audit(mode,candidate):
    pid=int(subprocess.check_output(['systemctl','show',SERVICE,'-p','MainPID','--value'],text=True).strip())
    need(pid>1,'SERVICE_PID_MISSING')
    env=(pathlib.Path('/proc')/str(pid)/'environ').read_bytes();settings={}
    for entry in env.split(b'\0'):
        if b'=' not in entry:continue
        k,v=entry.split(b'=',1)
        if k.startswith((b'AZBAZE_',b'AZ_BAZE_',b'AZ_',b'IDENT_')):
            try:settings[k.decode()]=v.decode()
            except UnicodeError:pass
    del env
    dbpath=pathlib.Path(settings.get('AZBAZE_DB','/var/lib/az-baze/auth.db'))
    need(dbpath.is_absolute() and dbpath.is_file(),'AUTH_DB_NOT_FOUND')
    uid=pwd.getpwnam('azadmin').pw_uid;gid=grp.getgrnam('www-data').gr_gid
    with tempfile.TemporaryDirectory(prefix='az-readonly-r6-') as tmp:
        d=pathlib.Path(tmp);os.chmod(d,0o700);dest=d/'auth-copy.db'
        src=sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True,timeout=10);out=sqlite3.connect(str(dest),timeout=10)
        try:src.execute('PRAGMA query_only=ON');src.backup(out)
        finally:out.close();src.close()
        os.chmod(dest,0o600);os.chown(dest,uid,gid)
        def write(p,b):
            p.write_bytes(b);os.chmod(p,0o600);os.chown(p,uid,gid)
        for name in ('sandbox.py','shadow.py','xlsx_memory.py'):write(d/name,PAYLOAD[name].encode())
        
        if mode=='PREFLIGHT':
            for name in ('report_storage.py','index.html'):write(d/name,candidate[name])
        write(d/'probe-file',b'probe');write(d/'credentials-test.key',base64.urlsafe_b64encode(os.urandom(32))+b'\n')
        os.chown(d,uid,gid)
        prefix=['runuser','-u','azadmin','-g','www-data','--',str(ROOT/'venv/bin/python'),'-B']
        print('AZ_MONTHLY_PLAN_SHADOW_BEGIN='+mode+'; NO_PRODUCTION_WRITES',flush=True)
        r=subprocess.run(prefix+[str(d/'shadow.py'),str(d),mode],cwd=ROOT,input=json.dumps(settings),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900,errors='replace')
        del settings
        prefixes=('AZ_AUDIT_KERNEL_ISOLATION=','AZ_R6_XLSX_SCRATCH=','AZ_AUDIT_INSTALLED_APP=','AZ_MONTHLY_PLAN_')
        lines=[l for l in r.stdout.splitlines() if l.startswith(prefixes)]
        for line in lines:print(line,flush=True)
        need(r.returncode==0 and any(l.startswith('AZ_MONTHLY_PLAN_SHADOW=PASS;') for l in lines),'SHADOW_TEST_FAILED; SEE_RESULTS')
    print('AZ_MONTHLY_PLAN_SHADOW_COMPLETE; AUTH_COPY_REMOVED; NO_REAL_ACCOUNTS; NO_PRODUCTION_WRITES',flush=True)








def atomic_replace(path,content,st):
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.retail-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));os.fchown(f.fileno(),st.st_uid,st.st_gid)
            f.write(content);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
        dfd=os.open(path.parent,os.O_DIRECTORY|os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    finally:
        if os.path.exists(name):os.unlink(name)



SITE=pathlib.Path('/var/www/az-baze.ru/reports')
def path_for(name):return (ROOT if name.endswith('.py') else SITE)/name
def file_bytes(p):
    need(p.is_file() and p.resolve()==p and not p.is_symlink(),'FILE_PATH_INVALID '+p.name)
    return p.read_bytes()
def digest(b):return hashlib.sha256(b).hexdigest()
def verify_paths(expected):
    for p,h in expected.items():
        if h is None:need(not os.path.lexists(p),'UNEXPECTED_FILE '+p.name)
        else:need(digest(file_bytes(p))==h,'RUNTIME_HASH_CHANGED '+p.name)
BASE={
    'report_storage.py':'91af9a91334d3cceeda95f809ffd3e3e1f0e2a82f8834ae8a1fff858ef9390c4',
    'index.html':'5080a726fcd4fb25e54da3ee0933c646f2aab3128342854b532ae95398685d18',
    'period-view.js':'ccbe2d7cd8b824c3cc0ab7ad382d2087819c3ea2f4e06af6a7d855cffe53d1ec',
    'retail_report.py':'27b9d3275f85c7a4c9828845a670f257aa7e4477244e2e5fbce86c6b46b72d48',
    'management-retail-paid.js':'616173b8c587b3ad975349d6a45b66e51e9191a2f1307b4a96fe169f5f030d6b',
    'ident_retail.py':'5b3812ce38e43f42e82f6307b41c2f6b51f10a3b37a8bb17eb4aefeaacd8bfd2',
}
def main():
    need(os.geteuid()==0 and socket.gethostname().split('.')[0]=='vdska','WRONG_HOST_OR_USER')
    health()
    names=('report_storage.py','index.html','period-view.js')
    addition='management-monthly-plan.js'
    paths={n:path_for(n) for n in (*names,addition)}
    original={n:file_bytes(paths[n]) for n in names}
    stats={n:paths[n].stat() for n in names}
    protect_names=('retail_report.py','management-retail-paid.js','ident_retail.py','ident_az_reports.py','ident_az_v2.py','ident_ztl.py','az_readonly_access.py','completed_visit_totals.py','cash_payments.py','server.py','app.py','management-ident-daily.js','doctor-balance.js')
    protected={path_for(n):digest(file_bytes(path_for(n))) for n in protect_names}
    for n in protect_names:
        if n in BASE:need(protected[path_for(n)]==BASE[n],'PROTECTED_RETAIL_SOURCE_CHANGED '+n)
    if os.path.lexists(paths[addition]):
        need(file_bytes(paths[addition])==PAYLOAD[addition].encode(),'UNKNOWN_EXISTING_PLAN_MODULE')
        need(b'managementMonthlyPlans=monthly_plans,' in original['report_storage.py'] and b'azManagementMonthlyPlan?.configure(payload.managementMonthlyPlans)' in original['report_storage.py'] and b'management-monthly-plan.js?v=20270102-r2' in original['index.html'] and b'azManagementMonthlyPlan?.dateValue(' in original['period-view.js'],'INCOMPLETE_PRIOR_INSTALL')
        audit('INSTALLED',{})
        print('AZ_MONTHLY_PLAN_R2=ALREADY_INSTALLED; REAUDIT_PASS; NO_RESTART',flush=True)
        return
    initial={**protected,**{paths[n]:BASE[n] for n in names},paths[addition]:None}
    verify_paths(initial)
    ns={};exec(compile(PAYLOAD['patch_runtime.py'],'patch_runtime.py','exec'),ns)
    candidate={n:ns[f](original[n].decode()).encode() for n,f in zip(names,('report','index','period'))}
    candidate[addition]=PAYLOAD[addition].encode()
    for n in names:print('BASE_SHA256 '+n+'='+initial[paths[n]],flush=True)
    compile(candidate['report_storage.py'],'report_storage.py','exec')
    if shutil.which('node'):
        js=[candidate['period-view.js'],candidate[addition]]
        js.extend(m.encode() for m in re.findall(r'<script>(.*?)</script>',candidate['index.html'].decode(),re.S))
        for source in js:subprocess.run(['node','--check','-'],input=source,check=True,timeout=30)
        print('JAVASCRIPT_SYNTAX=PASS',flush=True)
    else:print('JAVASCRIPT_SYNTAX=LOCAL_PRETEST; NODE_NOT_INSTALLED_ON_SERVER',flush=True)
    audit('PREFLIGHT',candidate)
    verify_paths(initial);health()
    print('AZ_MONTHLY_PLAN_PREFLIGHT=PASS; SAVED_PLAN; FACT_AND_RETAIL_VALUES_IDENTICAL; DASHBOARD_UNCHANGED; NO_PRODUCTION_WRITES',flush=True)
    backup=pathlib.Path(tempfile.mkdtemp(prefix='monthly-plan-r2-',dir='/var/backups/az-baze'))
    os.chmod(backup,0o700)
    for n in names:
        (backup/n).write_bytes(original[n]);os.chmod(backup/n,0o600)
    print('BACKUP='+str(backup),flush=True)
    committed=[]
    final={**protected,**{paths[n]:digest(b) for n,b in candidate.items()}}
    try:
        verify_paths(initial)
        for n in (addition,'period-view.js','index.html','report_storage.py'):
            verify_paths({paths[n]:initial[paths[n]]})
            st=stats[n] if n in stats else stats['index.html']
            committed.append(n)
            atomic_replace(paths[n],candidate[n],st)
        verify_paths(final)
        subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
        health();verify_paths(final)
        audit('INSTALLED',{})
        verify_paths(final);health()
    except BaseException:
        for n in reversed(committed):
            p=paths[n]
            if n in original:
                if p.is_file() and sha(p)==digest(candidate[n]):atomic_replace(p,original[n],stats[n])
                elif p.is_file() and sha(p)==digest(original[n]):pass
                else:raise RuntimeError('ROLLBACK_UNKNOWN_FILE '+n)
            elif os.path.lexists(p):
                need(p.is_file() and not p.is_symlink() and sha(p)==digest(candidate[n]),'ROLLBACK_UNKNOWN_FILE '+n)
                p.unlink()
        verify_paths(initial)
        subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
        health();print('AZ_MONTHLY_PLAN_ROLLBACK=PASS',flush=True);raise
    for n in candidate:print('RUNTIME_SHA256 '+n+'='+final[paths[n]],flush=True)
    print('AZ_MONTHLY_PLAN_R2=PASS; INDEPENDENT_PLAN; EXISTING_DUE_FORMULA; NO_VIRTUAL_FACT_ROWS; RETAIL_FINANCIAL_ALGORITHMS_RIGHTS_DATA_UNCHANGED; ONLY_AZ_SERVICE_RESTARTED; SERVICE_ACTIVE; BROWSER_VISUAL_NOT_RUN',flush=True)
if __name__=='__main__':main()
